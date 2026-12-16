#!/usr/bin/env python3
"""
tools/kfind.py — 本地多份 Linux 内核 / SDK 符号极速定位工具（基于 Universal Ctags）

用途：
  在查本地 Linux 内核源码（项目缓存 v6.6 / 完整主线 v6.18.68 / RK3576 SDK kernel-6.1 / U-Boot）时，
  先用 ctags 索引毫秒级定位函数 / 结构体 / 宏的精确文件路径与行号，避免 Agent 全目录盲搜浪费 Token。
  完整内核建索引时自动排除与嵌入式 ARM 无关的冷门架构（mips/powerpc/s390/sparc 等），索引更小、命中更干净。

内置源码别名（--source / -s）：
  v6.6    -> help-docs/kernel-src-v6.6                         （项目默认主线缓存）
  v6.18   -> E:/HongWork/MySelf/MyKnowledge/linux-6.18.68       （本地完整 Linux 6.18.68 主线）
  rk6.1   -> D:/HongWork/MySelf/MyKnowledge/rk3576_sdk/kernel-6.1（RK3576 SDK 内核 6.1）
  rkuboot -> D:/HongWork/MySelf/MyKnowledge/rk3576_sdk/u-boot    （RK3576 SDK U-Boot）

用法示例：
  # 1. 为某个源建索引（或一次建全部）
  python tools/kfind.py --build -s v6.18
  python tools/kfind.py --build -s rk6.1

  # 2. 精确查询符号定义（默认查 v6.6；切 -s v6.18 或 -s rk6.1 查大源码树）
  python tools/kfind.py pci_device_add
  python tools/kfind.py -s v6.18 pci_device_add --show 25
  python tools/kfind.py -s rk6.1 rockchip_pinctrl_probe --path rockchip

  # 3. 按类型 / 前缀过滤
  python tools/kfind.py -s v6.18 pci_dev --kind struct
  python tools/kfind.py -s rk6.1 dw_pcie_ --prefix --limit 15
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE_PRESETS: dict[str, Path] = {
    "v6.6": Path("help-docs/kernel-src-v6.6"),
    "v6.18": Path(r"E:\HongWork\MySelf\MyKnowledge\linux-6.18.68"),
    "rk6.1": Path(r"D:\HongWork\MySelf\MyKnowledge\rk3576_sdk\kernel-6.1"),
    "rkuboot": Path(r"D:\HongWork\MySelf\MyKnowledge\rk3576_sdk\u-boot"),
}

DEFAULT_SOURCE = "v6.6"
TAGS_FILENAME = ".tags"

# 嵌入式 ARM/ARM64（附带 x86/riscv 对照）写文档时，剔除无关冷门架构与嵌套重复目录，
# 能把内核索引体积砍掉一半、大幅减少同名函数干扰。
KERNEL_EXCLUDES = [
    ".git",
    "Documentation",
    "tools/testing",
    "samples",
    "linux-6.18.68",  # 防止重复解压子目录污染
    "arch/alpha",
    "arch/arc",
    "arch/csky",
    "arch/hexagon",
    "arch/loongarch",
    "arch/m68k",
    "arch/microblaze",
    "arch/mips",
    "arch/nios2",
    "arch/openrisc",
    "arch/parisc",
    "arch/powerpc",
    "arch/s390",
    "arch/sh",
    "arch/sparc",
    "arch/um",
    "arch/xtensa",
]

KIND_SHORT = {
    "f": "func",
    "function": "func",
    "s": "struct",
    "struct": "struct",
    "u": "union",
    "union": "union",
    "e": "enum_val",
    "enumerator": "enum_val",
    "g": "enum",
    "enum": "enum",
    "t": "typedef",
    "typedef": "typedef",
    "d": "macro",
    "macro": "macro",
    "v": "var",
    "variable": "var",
    "m": "member",
    "member": "member",
    "p": "proto",
    "prototype": "proto",
}


def find_ctags() -> str:
    found = shutil.which("ctags")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidate = Path(local_app) / "Programs" / "ctags" / "ctags.exe"
    if candidate.is_file():
        return str(candidate)
    sys.exit(
        "错误：未找到 ctags 可执行文件。请确认 Universal Ctags 已安装并在 PATH 中。"
    )


def build_tags(kernel_dir: Path) -> Path:
    if not kernel_dir.is_dir():
        sys.exit(f"错误：源码目录不存在：{kernel_dir}")
    ctags = find_ctags()
    tags_file = kernel_dir / TAGS_FILENAME
    cmd = [
        ctags,
        "-R",
        "--languages=C,C++,Asm",
        "--c-kinds=+p",
        "--fields=+nK",
        "--extras=+q",
    ]
    for ex in KERNEL_EXCLUDES:
        cmd.append(f"--exclude={ex}")
    cmd.extend(["-f", str(tags_file), "."])

    print(f"正在为 {kernel_dir} 构建 ctags 索引（已过滤冷门架构）...", file=sys.stderr)
    res = subprocess.run(cmd, cwd=str(kernel_dir), capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit(f"ctags 构建失败：\n{res.stderr}")
    size_mb = tags_file.stat().st_size / (1024 * 1024)
    print(f"索引已生成：{tags_file} ({size_mb:.1f} MB)", file=sys.stderr)
    return tags_file


def _parse_line(raw: str) -> tuple[str, str, str, str] | None:
    if raw.startswith("!_TAG_"):
        return None
    parts = raw.rstrip("\r\n").split("\t")
    if len(parts) < 3:
        return None
    name = parts[0]
    filepath = parts[1].replace("\\", "/")
    line_no = ""
    tag_kind = ""
    for field in parts[3:]:
        if field.startswith("line:"):
            line_no = field[5:]
        elif field.startswith("kind:"):
            tag_kind = field[5:]
        elif field in KIND_SHORT:
            tag_kind = field
    return name, filepath, line_no or "?", KIND_SHORT.get(tag_kind, tag_kind or "-")


def _bisect_tags(tags_file: Path, target: str) -> int:
    """利用 ctags 默认按符号名排序的特性二分定位起始字节偏移，百 MB 索引毫秒级命中。"""
    size = tags_file.stat().st_size
    lo, hi = 0, size
    target_b = target.encode("utf-8")
    with tags_file.open("rb") as fh:
        while lo < hi:
            mid = (lo + hi) // 2
            fh.seek(mid)
            if mid > 0:
                fh.readline()
            pos = fh.tell()
            line = fh.readline()
            if not line:
                hi = mid
                continue
            tab = line.find(b"\t")
            key = line[:tab] if tab != -1 else line
            if key < target_b:
                lo = fh.tell()
            else:
                hi = mid
        # 回退一行边界确保不错过同前缀首条
        fh.seek(max(0, lo - 4096))
        if lo > 4096:
            fh.readline()
        return fh.tell()


def query_tags(
    tags_file: Path,
    symbol: str,
    prefix: bool = False,
    kind: str | None = None,
    path_filter: str | None = None,
    limit: int = 20,
) -> list[dict[str, str]]:
    want_kind = KIND_SHORT.get(kind, kind) if kind else None
    start_offset = _bisect_tags(tags_file, symbol)
    matches: list[dict[str, str]] = []

    with tags_file.open("rb") as fh:
        fh.seek(start_offset)
        for raw_b in fh:
            raw = raw_b.decode("utf-8", errors="replace")
            if raw.startswith("!_TAG_"):
                continue
            tab = raw.find("\t")
            if tab == -1:
                continue
            name = raw[:tab]
            if name < symbol:
                continue
            if prefix:
                if not name.startswith(symbol):
                    break
            else:
                if name != symbol:
                    break

            parsed = _parse_line(raw)
            if not parsed:
                continue
            name, filepath, line_no, kind_display = parsed
            if path_filter and path_filter not in filepath:
                continue
            if want_kind and kind_display != want_kind:
                continue

            matches.append(
                {
                    "name": name,
                    "path": filepath,
                    "line": line_no,
                    "kind": kind_display,
                }
            )
            if len(matches) >= limit:
                break
    return matches


def show_snippet(base_dir: Path, rel_path: str, line_no: int, context: int) -> None:
    filepath = Path(rel_path)
    if not filepath.is_absolute():
        filepath = base_dir / filepath
    if not filepath.is_file():
        return
    start = max(1, line_no - 2)
    end = line_no + context
    with filepath.open("r", encoding="utf-8", errors="replace") as fh:
        for idx, text in enumerate(fh, start=1):
            if idx < start:
                continue
            if idx > end:
                break
            marker = ">" if idx == line_no else " "
            print(f"  {marker} {idx:5d}: {text.rstrip()}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="本地 Linux 内核 / SDK 符号极速定位（支持二分查找百 MB 索引）"
    )
    parser.add_argument("symbol", nargs="?", help="要查询的函数/结构体/宏名称")
    parser.add_argument(
        "-s",
        "--source",
        choices=sorted(SOURCE_PRESETS.keys()),
        default=DEFAULT_SOURCE,
        help=f"源码别名（默认：{DEFAULT_SOURCE}；可选：{', '.join(sorted(SOURCE_PRESETS.keys()))}）",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="自定义源码目录（指定后会覆盖 --source）",
    )
    parser.add_argument(
        "--list-sources",
        action="store_true",
        help="列出所有内置源码别名及索引状态",
    )
    parser.add_argument(
        "--build",
        action="store_true",
        help="为当前源码目录构建/重建 .tags 索引",
    )
    parser.add_argument(
        "--prefix",
        action="store_true",
        help="按前缀匹配符号（默认精确匹配）",
    )
    parser.add_argument(
        "--kind",
        help="过滤符号类型（f/func, s/struct, d/macro, t/typedef, p/proto）",
    )
    parser.add_argument(
        "--path",
        dest="path_filter",
        help="按路径关键词过滤（例如 drivers/pci 或 rockchip）",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="最多输出条数（默认 20）",
    )
    parser.add_argument(
        "--show",
        type=int,
        default=0,
        help="对第一条命中结果顺带展示向下 N 行源码（默认 0 不展示）",
    )
    args = parser.parse_args()

    if args.list_sources:
        for alias, path in SOURCE_PRESETS.items():
            tags = path / TAGS_FILENAME
            if not path.is_dir():
                status = "目录不存在"
            elif tags.is_file():
                mb = tags.stat().st_size / (1024 * 1024)
                status = f"已建索引 ({mb:.1f} MB)"
            else:
                status = "未建索引（可运行 --build）"
            print(f"  {alias:8s} -> {path}  [{status}]")
        return

    base_dir = args.dir if args.dir is not None else SOURCE_PRESETS[args.source]
    tags_file = base_dir / TAGS_FILENAME
    if args.build or not tags_file.is_file():
        build_tags(base_dir)
        if args.build and not args.symbol:
            return

    if not args.symbol:
        parser.print_help()
        return

    hits = query_tags(
        tags_file,
        symbol=args.symbol,
        prefix=args.prefix,
        kind=args.kind,
        path_filter=args.path_filter,
        limit=args.limit,
    )
    if not hits:
        print(f"未找到符号：{args.symbol}（目录：{base_dir}）")
        sys.exit(1)

    for i, item in enumerate(hits, start=1):
        full_path = (base_dir / item["path"]).as_posix()
        print(f"{i:2d}. [{item['kind']:7s}] {item['name']}  ->  {full_path}:{item['line']}")

    if args.show > 0 and hits[0]["line"].isdigit():
        print()
        show_snippet(base_dir, hits[0]["path"], int(hits[0]["line"]), args.show)


if __name__ == "__main__":
    main()
