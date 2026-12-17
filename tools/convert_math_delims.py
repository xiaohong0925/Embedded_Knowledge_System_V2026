# -*- coding: utf-8 -*-
"""把 6 个含真实数学式的文档从 $...$ / $$...$$ 迁移到 arithmatex 的 \\( \\) / \\[ \\] 定界符，
并顺手修复 \\mathbf{\\text{}} 嵌套与 \\text{ KB} 前导空格问题。只处理围栏代码块之外的文本。"""
import re, sys

FILES = [
    r"docs/B. 总线协议/D. 专用网络总线/B-D.10.2_PCIe枚举与配置空间.md",
    r"docs/B. 总线协议/D. 专用网络总线/B-D.10.2_PCIe枚举与配置空间_resources.md",
    r"docs/B. 总线协议/D. 专用网络总线/B-D.10.3_PCIe Linux驱动与DMA.md",
    r"docs/B. 总线协议/D. 专用网络总线/B-D.10.4_PCIe进阶Gen456信号完整性与AER.md",
    r"docs/02-核心机制深度解析/第15章 电源管理/15.2.2_cpufreq与P-state.md",
    r"docs/02-核心机制深度解析/第15章 电源管理/15.3.1_DVFS功耗模型.md",
]

FENCE_RE = re.compile(r"^\s*(```|~~~)")

def split_code_segments(text):
    """切成 [ (is_code, segment) ]，围栏代码块整块保留不处理。"""
    lines = text.split("\n")
    segs, cur, in_code, fence = [], [], False, None
    for ln in lines:
        m = FENCE_RE.match(ln)
        if m and not in_code:
            segs.append((False, "\n".join(cur) + "\n")); cur = []
            in_code, fence = True, m.group(1)
            segs.append((True, ln + "\n"))
        elif m and in_code and ln.strip().startswith(fence):
            segs.append((True, ln + "\n")); in_code = False; fence = None
            cur = []
        elif in_code:
            segs.append((True, ln + "\n"))
        else:
            cur.append(ln)
    if cur:
        segs.append((False, "\n".join(cur)))
    return segs

def convert(seg):
    # 先处理块级 $$...$$（可能跨行）
    seg = re.sub(r"\$\$(.+?)\$\$", lambda m: r"\[" + m.group(1).strip() + r"\]", seg, flags=re.S)
    # 再处理行内 $...$
    seg = re.sub(r"\$([^$\n]+?)\$", lambda m: r"\(" + m.group(1).strip() + r"\)", seg)
    # 修复 \mathbf{32\text{ KB}} 这类嵌套：改为 \textbf{32 KB}
    seg = re.sub(r"\\mathbf\{([^{}]*?)\\text\{\s*([^{}]*?)\}\s*\}",
                 lambda m: r"\textbf{%s %s}" % (m.group(1).strip(), m.group(2).strip()), seg)
    # 修复 \text{ KB} 前导空格：4\text{ KB} -> 4~\text{KB}
    seg = re.sub(r"\\text\{\s+([^{}]*?)\}", r"~\\text{\1}", seg)
    return seg

for f in FILES:
    with open(f, encoding="utf-8") as fh:
        text = fh.read()
    out = "".join(seg if is_code else convert(seg) for is_code, seg in split_code_segments(text))
    with open(f, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    print("converted:", f)

# 校验：这 6 个文件的非代码区不应再有 $
for f in FILES:
    text = open(f, encoding="utf-8").read()
    leftover = [s for is_code, s in split_code_segments(text) if not is_code and "$" in s]
    if leftover:
        print("WARN leftover $ in", f)
        for s in leftover:
            for ln in s.split("\n"):
                if "$" in ln:
                    print("   ", ln[:120])
print("done")
