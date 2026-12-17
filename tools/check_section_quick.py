#!/usr/bin/env python3
"""Quick one-command static checker for a single Markdown section (T0/T1/T2).

Usage:
    python tools/check_section_quick.py "docs/.../X.Y.Z_标题.md"
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET


def check_markdown(md_path: pathlib.Path) -> int:
    if not md_path.exists():
        print(f"[FAIL] File not found: {md_path}")
        return 2

    text = md_path.read_text(encoding="utf-8")
    base_dir = md_path.parent
    errors: list[str] = []
    warnings: list[str] = []

    # Strip fenced code blocks when scanning prose rules
    prose_lines: list[tuple[int, str]] = []
    in_fence = False
    fence_lang = ""
    bash_dollar_lines: list[int] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if stripped.startswith("```"):
            if not in_fence:
                in_fence = True
                fence_lang = stripped[3:].strip().lower()
            else:
                in_fence = False
                fence_lang = ""
            continue
        if in_fence:
            if fence_lang in ("bash", "sh", "shell", "console") and re.match(r"^\s*\$\s+\S", line):
                bash_dollar_lines.append(idx)
        else:
            prose_lines.append((idx, line))

    prose_text = "\n".join(line for _, line in prose_lines)

    # 1. Check referenced SVGs (existence + XML well-formedness + risky Windows glyphs)
    svg_refs = re.findall(r"!\[[^\]]*\]\(([^)]+\.svg)\)", prose_text)
    for rel in svg_refs:
        p = (base_dir / urllib.parse.unquote(rel)).resolve()
        if not p.exists():
            errors.append(f"Missing SVG: {rel}")
            continue
        raw = p.read_text(encoding="utf-8")
        try:
            root = ET.fromstring(raw)
            if not root.tag.endswith("svg"):
                errors.append(f"Not an <svg> root: {rel}")
        except ET.ParseError as exc:
            errors.append(f"Invalid SVG XML in {rel}: {exc}")
        bad_glyphs = [ch for ch in ("✓", "✕", "✖", "↔") if ch in raw]
        if bad_glyphs:
            warnings.append(f"SVG {rel} contains Windows msyh risky glyphs: {bad_glyphs}")

    # 2. Check referenced iframe HTMLs (existence + <noscript> + optional node JS syntax check)
    # Note: MkDocs pretty URLs render foo.md as foo/index.html, so src="../html/..." maps to base_dir/html/...
    iframe_refs = re.findall(r'<iframe[^>]+src="([^"]+\.html)"', text)
    node_bin = shutil.which("node")
    for rel in iframe_refs:
        decoded = urllib.parse.unquote(rel)
        p = (base_dir / decoded).resolve()
        if not p.exists() and decoded.startswith("../"):
            alt = (base_dir / decoded[3:]).resolve()
            if alt.exists():
                p = alt
        if not p.exists():
            errors.append(f"Missing iframe HTML: {rel}")
            continue
        raw = p.read_text(encoding="utf-8")
        if "<noscript>" not in raw or "</noscript>" not in raw:
            errors.append(f"Iframe HTML missing <noscript> fallback: {rel}")
        scripts = re.findall(r"<script>([\s\S]*?)</script>", raw)
        if scripts and node_bin:
            for si, code in enumerate(scripts, start=1):
                proc = subprocess.run(
                    [node_bin, "-e", "new Function(require('fs').readFileSync(0,'utf8'))"],
                    input=code.encode("utf-8"),
                    capture_output=True,
                )
                if proc.returncode != 0:
                    err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
                    errors.append(f"JS syntax error in {rel} script#{si}: {err_msg}")

    # 3. Check relative .md links and external links target="_blank"
    for m in re.finditer(r"\[[^\]]+\]\(([^)#\s]+\.md)(?:#[^)]*)?\)", prose_text):
        rel = m.group(1)
        if rel.startswith(("http://", "https://")):
            continue
        target = (base_dir / urllib.parse.unquote(rel)).resolve()
        if not target.exists():
            errors.append(f"Broken relative markdown link: {rel}")

    for m in re.finditer(r"\[[^\]]+\]\((https?://[^)\s]+)\)(\{[^}]*\})?", prose_text):
        attr = m.group(2) or ""
        if 'target="_blank"' not in attr:
            warnings.append(f"External link missing target=\"_blank\": {m.group(1)}")

    # 4. Check plan.md & agent.md §5/§14 style rules
    em_dash = prose_text.count("——")
    if em_dash:
        warnings.append(f"Em-dash '——' count = {em_dash} (plan.md R23: prefer colon/comma/parens)")

    lower_br = len(re.findall(r"<br\s*/?>", prose_text))
    if lower_br:
        errors.append(f"Lowercase <br> count = {lower_br} (plan.md R14: must use uppercase <BR>)")

    # Check raw HTML <a data-code-viewer> (must use Markdown + attr_list per agent.md §14)
    raw_code_links = re.findall(r"<a\b[^>]*data-code-viewer=", prose_text)
    if raw_code_links:
        errors.append(
            f"Raw HTML <a data-code-viewer> count = {len(raw_code_links)} "
            f"(agent.md §14: must use Markdown link + attr_list to avoid slug 404)"
        )

    # Check legacy $...$ / $$...$$ math delimiters outside inline code (plan.md R31)
    prose_no_inline_code = re.sub(r"`[^`\n]+`", "", prose_text)
    block_dollar_math = re.findall(r"\$\$[\s\S]+?\$\$", prose_no_inline_code)
    inline_dollar_math = re.findall(
        r"(?<!\$)\$(?!\$)(?=[^$\n]*[\\^_=×+\-*/])([^$\n]+?)(?<!\$)\$(?!\$)",
        prose_no_inline_code,
    )
    if block_dollar_math or inline_dollar_math:
        errors.append(
            f"Legacy $ math delimiters detected (block={len(block_dollar_math)}, "
            f"inline={len(inline_dollar_math)}) — plan.md R31 requires \\(...\\) / \\[...\\]"
        )

    # Check "wall of text" paragraphs (>220 chars single-line prose without <BR>, plan.md R24)
    wall_paras = []
    for idx, line in prose_lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith(("#", ">", "|", "-", "*", "!", "<", "```", "???", "<!--")) or re.match(r"^\d+\.\s", s):
            continue
        if "<BR>" in s or "<br>" in s:
            continue
        # Ignore markdown links/attr_list URLs when estimating visible reading length
        visible = re.sub(r"\[([^\]]+)\]\([^)]+\)(\{[^}]*\})?", r"\1", s)
        if len(visible) > 220:
            wall_paras.append((idx, len(visible), visible[:28]))
    if wall_paras:
        warnings.append(
            f"Long single-line paragraphs (>220 chars, plan.md R24呼吸感拆段): {wall_paras[:5]}"
        )

    if bash_dollar_lines:
        errors.append(f"Shell code block has leading '$ ' at lines {bash_dollar_lines} (plan.md R6)")

    you_over = []
    for para in re.split(r"\n\s*\n", prose_text):
        c = para.count("你")
        if c > 2:
            you_over.append((c, para.strip().splitlines()[0][:36]))
    if you_over:
        warnings.append(f"Paragraphs with >2 '你' (plan.md R12): {you_over}")

    # Adjacent blockquote check (missing <!-- --> separator between concept cards)
    lines = text.splitlines()
    for i in range(len(lines) - 2):
        if lines[i].lstrip().startswith(">") and lines[i + 1].strip() == "" and lines[i + 2].lstrip().startswith(">"):
            warnings.append(
                f"Adjacent blockquotes separated only by blank line around line {i + 2} "
                f"(add <!-- --> if two independent concept cards)"
            )

    # Summary output
    print(f"=== Quick Check: {md_path} ===")
    print(f"SVGs verified : {len(svg_refs)}")
    print(f"Iframes verified: {len(iframe_refs)} (JS check: {'node' if node_bin else 'skipped-no-node'})")
    if errors:
        print("\n[ERRORS]")
        for e in errors:
            print(f"  - {e}")
    if warnings:
        print("\n[WARNINGS]")
        for w in warnings:
            print(f"  - {w}")
    if not errors and not warnings:
        print("[PASS] All quick static checks clean.")
    elif not errors:
        print("[PASS WITH WARNINGS] No blocking errors.")
    else:
        print(f"[FAIL] {len(errors)} blocking error(s).")
    return 1 if errors else 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Usage: python tools/check_section_quick.py <md_path> [<md_path2> ...]")
        return 2
    rc = 0
    for arg in argv[1:]:
        rc |= check_markdown(pathlib.Path(arg))
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
