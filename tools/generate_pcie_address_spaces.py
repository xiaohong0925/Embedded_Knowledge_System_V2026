from pathlib import Path
from html import escape
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SVG_OUT = ROOT / "docs" / "B. 总线协议" / "D. 专用网络总线" / "svg" / "10.1-pcie-address-spaces.svg"
PNG_OUT = ROOT / "reviews" / "evidence" / "B-D.10" / "10.1-pcie-address-spaces-preview.png"
W, H = 1200, 760

svg = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 760" style="max-width:1100px;width:100%">',
    '<title>配置空间与 NVMe BAR0 窗口中同名偏移的区别</title>',
    '<style>text{font-family:"Noto Sans SC","Microsoft YaHei",sans-serif}.t{fill:#1f2328}.m{fill:#57606a}.b{stroke:#24292f}.box{fill:#f6f8fa}.cfg{fill:#eef4ff}.bar{fill:#e8f5e9}.warn{fill:#fff1d6}@media(prefers-color-scheme:dark){.t{fill:#d0d7de}.m{fill:#9aa7b4}.b{stroke:#d0d7de}.box{fill:#161b22}.cfg{fill:#17233b}.bar{fill:#173324}.warn{fill:#3c2f16}}</style>',
]

def stext(x, y, value, size=20, cls="t", anchor="start", weight=400):
    svg.append(f'<text class="{cls}" x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(value)}</text>')

def srect(x, y, w, h, cls="box", rx=8, width=2):
    svg.append(f'<rect class="b {cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="none" stroke-width="{width}"/>')

stext(600, 52, "同一个 0x08，落在两个不同的地址空间", 30, anchor="middle", weight=700)
stext(600, 86, "配置空间描述 BAR 窗口；VS 位于 BAR0 窗口内部", 20, "m", "middle")

srect(50, 125, 500, 430, "cfg")
stext(300, 170, "NVMe Function 的配置空间", 25, anchor="middle", weight=700)
stext(300, 202, "使用 setpci 按配置偏移访问", 18, "m", "middle")
srect(90, 240, 420, 72, "box", 3, 1)
stext(110, 272, "0x08", 21, weight=700)
stext(190, 272, "Revision ID／Class Code", 20)
stext(110, 297, "setpci -s 0000:62:00.0 08.l", 16, "m")
srect(90, 335, 420, 88, "warn", 3, 1)
stext(110, 369, "0x10", 21, weight=700)
stext(190, 369, "BAR0＝0xF4000004", 20)
stext(110, 402, "描述窗口基址与属性，不是 VS", 18, "m")
stext(300, 485, "Type 0 Header 中的寄存器", 19, "m", "middle")
stext(300, 520, "完整布局与分配过程归 B-D.10.2", 17, "m", "middle")

srect(650, 125, 500, 430, "bar")
stext(900, 170, "NVMe 控制器的 BAR0 窗口", 25, anchor="middle", weight=700)
stext(900, 202, "使用 pcimem 或 readl 按窗口内偏移访问", 18, "m", "middle")
stext(900, 244, "0xF4000000～0xF4003FFF（16 KB）", 20, anchor="middle", weight=700)
srect(690, 275, 420, 58, "box", 3, 1)
stext(710, 312, "＋0x0000  CAP", 20)
srect(690, 348, 420, 92, "warn", 3, 1)
stext(710, 383, "＋0x0008  VS＝0x00010400", 21, weight=700)
stext(710, 417, "NVMe 规范定义，不属于 PCIe Header", 17, "m")
stext(900, 485, "pcimem resource0 0x08 w", 18, "m", "middle")
stext(900, 520, "readl(dev->bar + NVME_REG_VS)", 18, "m", "middle")

svg.append('<path class="b" d="M 560 340 L 630 340" fill="none" stroke-width="3"/>')
svg.append('<polygon class="t" points="630,340 614,330 614,350" fill="currentColor"/>')
stext(595, 315, "定位", 18, "m", "middle")

srect(50, 595, 1100, 105, "box")
stext(600, 636, "软件动作与事务类型", 22, anchor="middle", weight=700)
stext(600, 674, "setpci → 配置事务    ｜    pcimem／readl → Memory Read    ｜    writel(q_db) → Posted Memory Write", 19, anchor="middle")
stext(600, 731, "依据：Linux v6.6 pci_regs.h、include/linux/nvme.h 与 NVMe Base Specification 2.2；地址和返回值为本页教学构造。", 16, "m", "middle")
svg.append('</svg>')
SVG_OUT.write_text("\n".join(svg) + "\n", encoding="utf-8")

img = Image.new("RGB", (W, H), "#ffffff")
d = ImageDraw.Draw(img)
font_path = r"C:\Windows\Fonts\msyh.ttc"
def font(size, bold=False):
    return ImageFont.truetype(font_path, size, index=0)

def rect(x, y, w, h, fill, outline="#24292f", width=2, radius=8):
    d.rounded_rectangle((x, y, x+w, y+h), radius=radius, fill=fill, outline=outline, width=width)

def text(x, y, value, size=20, fill="#1f2328", anchor="start", bold=False):
    f = font(size, bold)
    if anchor == "middle":
        box = d.textbbox((0, 0), value, font=f)
        x -= (box[2]-box[0]) / 2
    d.text((x, y), value, font=f, fill=fill)

text(600, 30, "同一个 0x08，落在两个不同的地址空间", 30, anchor="middle", bold=True)
text(600, 72, "配置空间描述 BAR 窗口；VS 位于 BAR0 窗口内部", 20, "#57606a", "middle")
rect(50, 125, 500, 430, "#eef4ff")
text(300, 150, "NVMe Function 的配置空间", 25, anchor="middle", bold=True)
text(300, 190, "使用 setpci 按配置偏移访问", 18, "#57606a", "middle")
rect(90, 240, 420, 72, "#f6f8fa", width=1, radius=3)
text(110, 250, "0x08", 21, bold=True)
text(190, 250, "Revision ID／Class Code", 20)
text(110, 282, "setpci -s 0000:62:00.0 08.l", 16, "#57606a")
rect(90, 335, 420, 88, "#fff1d6", width=1, radius=3)
text(110, 347, "0x10", 21, bold=True)
text(190, 347, "BAR0＝0xF4000004", 20)
text(110, 385, "描述窗口基址与属性，不是 VS", 18, "#57606a")
text(300, 465, "Type 0 Header 中的寄存器", 19, "#57606a", "middle")
text(300, 500, "完整布局与分配过程归 B-D.10.2", 17, "#57606a", "middle")
rect(650, 125, 500, 430, "#e8f5e9")
text(900, 150, "NVMe 控制器的 BAR0 窗口", 25, anchor="middle", bold=True)
text(900, 190, "使用 pcimem 或 readl 按窗口内偏移访问", 18, "#57606a", "middle")
text(900, 230, "0xF4000000～0xF4003FFF（16 KB）", 20, anchor="middle", bold=True)
rect(690, 275, 420, 58, "#f6f8fa", width=1, radius=3)
text(710, 288, "＋0x0000  CAP", 20)
rect(690, 348, 420, 92, "#fff1d6", width=1, radius=3)
text(710, 360, "＋0x0008  VS＝0x00010400", 21, bold=True)
text(710, 399, "NVMe 规范定义，不属于 PCIe Header", 17, "#57606a")
text(900, 465, "pcimem resource0 0x08 w", 18, "#57606a", "middle")
text(900, 500, "readl(dev->bar + NVME_REG_VS)", 18, "#57606a", "middle")
d.line((560, 340, 630, 340), fill="#24292f", width=3)
d.polygon([(630, 340), (614, 330), (614, 350)], fill="#24292f")
text(595, 292, "定位", 18, "#57606a", "middle")
rect(50, 595, 1100, 105, "#f6f8fa")
text(600, 615, "软件动作与事务类型", 22, anchor="middle", bold=True)
text(600, 655, "setpci → 配置事务    ｜    pcimem／readl → Memory Read    ｜    writel(q_db) → Posted Memory Write", 19, anchor="middle")
text(600, 716, "依据：Linux v6.6 pci_regs.h、include/linux/nvme.h 与 NVMe Base Specification 2.2；地址和返回值为本页教学构造。", 16, "#57606a", "middle")
PNG_OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(PNG_OUT)
print(SVG_OUT)
print(PNG_OUT)
