from pathlib import Path
from html import escape

OUT = Path(__file__).resolve().parents[1] / "docs" / "B. 总线协议" / "D. 专用网络总线" / "svg" / "10.1-pcie-memory-read-tlp-headers.svg"

parts = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="680" viewBox="0 0 1100 680">',
    '<title>32 位 Memory Read Request 与 Completion with Data 的 TLP 头部字段对照</title>',
    '<style>',
    'text { font-family: "Noto Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; }',
    '.fg { stroke: #24292f; } .txt { fill: #24292f; } .muted { fill: #57606a; }',
    '.box { fill: #f6f8fa; } .common { fill: #eef4ff; } .match { fill: #fff1d6; } .data { fill: #e8f5e9; }',
    '@media (prefers-color-scheme: dark) {',
    '  .fg { stroke: #d0d7de; } .txt { fill: #d0d7de; } .muted { fill: #9aa7b4; }',
    '  .box { fill: #161b22; } .common { fill: #17233b; } .match { fill: #3c2f16; } .data { fill: #173324; }',
    '}',
    '</style>',
]

def text(x, y, value, size=14, cls="txt", anchor="middle", weight="normal"):
    parts.append(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}">{escape(value)}</text>')

def rect(x, y, w, h, cls="box", rx=0):
    fills = {"box": "#f6f8fa", "common": "#eef4ff", "match": "#fff1d6", "data": "#e8f5e9"}
    parts.append(f'<rect class="fg {cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fills[cls]}" stroke-width="1.4"/>')

def row(x, y, dw, segments, height=62):
    text(x - 18, y + 37, dw, 13, "muted", "end")
    total = sum(segment[1] for segment in segments)
    cursor = x
    for label, share, cls in segments:
        width = 430 * share / total
        rect(cursor, y, width, height, cls)
        lines = label.split("\n")
        if len(lines) == 1:
            text(cursor + width / 2, y + 37, lines[0], 13)
        else:
            text(cursor + width / 2, y + 27, lines[0], 13)
            text(cursor + width / 2, y + 47, lines[1], 12, "muted")
        cursor += width

text(550, 40, "一次 32 位 Memory Read：Request 与 Completion 的字段对应", 21, weight="bold")
text(550, 68, "每个 DW（Double Word）为 4 字节；图中只展开本例所需字段", 13, "muted")

for x, title, subtitle in [
    (30, "Memory Read Request", "RC → NVMe Endpoint"),
    (560, "Completion with Data", "NVMe Endpoint → RC"),
]:
    rect(x, 94, 510, 494, "box", 8)
    text(x + 255, 130, title, 18, weight="bold")
    text(x + 255, 156, subtitle, 13, "muted")

row(85, 184, "DW0", [("Fmt／Type\n3DW、无数据", 0.58, "common"), ("Length＝1 DW", 0.42, "common")])
row(85, 254, "DW1", [("Requester ID", 0.46, "match"), ("Tag", 0.24, "match"), ("Last BE／First BE", 0.30, "box")])
row(85, 324, "DW2", [("Address[31:2]／00\n线上地址＝BAR0 窗口基址＋0x08", 1, "common")])
row(85, 410, "Data", [("无数据载荷\nVS 仍在 Endpoint 中", 1, "box")])
text(285, 518, "请求只说明“读哪里、读多少、回程找谁”", 13, "muted")

row(615, 184, "DW0", [("Fmt／Type\n3DW、有数据", 0.58, "common"), ("Length＝1 DW", 0.42, "common")])
row(615, 254, "DW1", [("Completer ID", 0.40, "box"), ("Completion Status\nSuccessful", 0.31, "common"), ("Byte Count＝4", 0.29, "common")])
row(615, 324, "DW2", [("Requester ID", 0.46, "match"), ("Tag", 0.24, "match"), ("Lower Address", 0.30, "box")])
row(615, 410, "Data", [("0x00010400\nVS，4 字节", 1, "data")])
text(815, 518, "完成包带回状态、匹配信息和 VS 数据", 13, "muted")

parts.append('<path class="fg" d="M 405 610 L 695 610" fill="none" stroke-width="1.5"/>')
parts.append('<polygon class="txt" points="695,610 683,604 683,616"/>')
parts.append('<polygon class="txt" points="405,610 417,604 417,616"/>')
text(550, 603, "Requester ID／Tag 相同", 14, weight="bold")
text(550, 643, "Request 没有 VS 数据；Completion 才携带 4 字节结果", 14, "muted")
parts.append('</svg>')

OUT.write_text("\n".join(parts) + "\n", encoding="utf-8")
print(OUT)
