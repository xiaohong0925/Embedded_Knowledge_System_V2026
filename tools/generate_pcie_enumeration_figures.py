from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SVG_DIR = ROOT / "docs/B. 总线协议/D. 专用网络总线/svg"
PREVIEW_DIR = ROOT / "reviews/evidence/B-D.10"
SVG_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)


def font(size, bold=False):
    names = [
        "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
    ]
    for name in names:
        if Path(name).exists():
            return ImageFont.truetype(name, size)
    return ImageFont.load_default()


class Drawing:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.svg = []
        self.image = Image.new("RGB", (width, height), "white")
        self.draw = ImageDraw.Draw(self.image)

    def rect(self, x, y, w, h, shaded=False, width=2):
        fill = "currentColor" if shaded else "none"
        opacity = ' fill-opacity="0.07"' if shaded else ""
        self.svg.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" '
            f'fill="{fill}"{opacity} stroke="currentColor" stroke-width="{width}"/>'
        )
        self.draw.rounded_rectangle(
            (x, y, x + w, y + h), radius=5, fill="#eef3f7" if shaded else "white",
            outline="#263746", width=width
        )

    def line(self, x1, y1, x2, y2, width=2):
        self.svg.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="currentColor" stroke-width="{width}"/>'
        )
        self.draw.line((x1, y1, x2, y2), fill="#263746", width=width)

    def text(self, x, y, value, size=20, anchor="start", bold=False):
        self.svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="currentColor" '
            f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(value)}</text>'
        )
        pil_anchor = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
        self.draw.text((x, y), value, font=font(size, bold), fill="#172733", anchor=pil_anchor)

    def save(self, stem):
        source = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'style="max-width:{self.width}px;width:100%">\n'
            f'<title>{escape(stem)}</title>\n' + "\n".join(self.svg) + "\n</svg>\n"
        )
        (SVG_DIR / f"{stem}.svg").write_text(source, encoding="utf-8")
        self.image.save(PREVIEW_DIR / f"{stem}-preview.png")


def config_space():
    d = Drawing(1100, 650)
    d.text(550, 38, "每个 PCIe Function 的配置空间：4 KB", 28, "middle", True)
    d.text(550, 70, "偏移从该 Function 的 0x00 起算，不是 ECAM 窗口的绝对地址", 18, "middle")

    x, y, total = 70, 110, 960
    widths = [180, 260, 520]
    labels = [
        ("0x00～0x3F", "64 字节标准 Header"),
        ("0x40～0xFF", "传统 Capability 区"),
        ("0x100～0xFFF", "Extended Capability 区"),
    ]
    cur = x
    for i, (w, lines) in enumerate(zip(widths, labels)):
        d.rect(cur, y, w, 92, shaded=i != 1)
        d.text(cur + w / 2, y + 34, lines[0], 20, "middle", True)
        d.text(cur + w / 2, y + 66, lines[1], 16, "middle")
        cur += w

    d.text(70, 254, "Type 0 Header：Endpoint 等普通 Function", 23, "start", True)
    d.text(590, 254, "Type 1 Header：Root Port／Switch 端口等桥", 23, "start", True)
    left = [
        ("0x00", "Vendor ID／Device ID"),
        ("0x04", "Command／Status"),
        ("0x08", "Revision ID／Class Code"),
        ("0x0E", "Header Type＝0"),
        ("0x10～0x24", "BAR0～BAR5"),
        ("0x2C", "Subsystem Vendor／Device ID"),
        ("0x30", "Expansion ROM Base"),
        ("0x34", "Capabilities Pointer"),
        ("0x3C", "Interrupt Line／Pin"),
    ]
    right = [
        ("0x00", "Vendor ID／Device ID"),
        ("0x04", "Command／Status"),
        ("0x0E", "Header Type＝1"),
        ("0x10／0x14", "BAR0／BAR1"),
        ("0x18", "Primary Bus Number"),
        ("0x19", "Secondary Bus Number"),
        ("0x1A", "Subordinate Bus Number"),
        ("0x1C～0x33", "下游 I/O／Memory 窗口"),
        ("0x3E", "Bridge Control"),
    ]
    for base_x, rows in [(70, left), (590, right)]:
        d.rect(base_x, 280, 440, 320)
        for i, (offset, label) in enumerate(rows):
            row_y = 280 + i * 35
            if i:
                d.line(base_x, row_y, base_x + 440, row_y, 1)
            d.line(base_x + 120, row_y, base_x + 120, row_y + 35, 1)
            d.text(base_x + 60, row_y + 24, offset, 17, "middle", True)
            d.text(base_x + 135, row_y + 24, label, 17)
    d.text(550, 628, "Type 0／1 Header 是配置空间布局；Type 0／1 Configuration TLP 是访问事务，二者不要混称。", 18, "middle")
    d.save("10.2-pcie-config-space")


def bar_layout():
    d = Drawing(1100, 520)
    d.text(550, 38, "Memory BAR：属性位、大小掩码与 64 位地址", 28, "middle", True)
    d.text(70, 90, "一个 32 位 BAR 槽位", 22, "start", True)
    parts = [
        (590, "31:4", "可编程基地址／大小时读回的地址掩码"),
        (110, "3", "Prefetchable"),
        (150, "2:1", "00＝32 位\n10＝64 位"),
        (110, "0", "0＝Memory"),
    ]
    x = 70
    for w, bits, label in parts:
        d.rect(x, 120, w, 100, shaded=bits != "31:4")
        d.text(x + w / 2, 150, bits, 20, "middle", True)
        for j, line in enumerate(label.split("\n")):
            d.text(x + w / 2, 183 + j * 24, line, 16, "middle")
        x += w
    d.text(70, 255, "bit 0＝1 时是 I/O BAR：地址掩码使用 bits 31:2，bit 1 保留，不套用 Memory 类型位。", 18)

    d.text(70, 310, "64 位 Memory BAR 占用相邻两个槽位", 22, "start", True)
    d.rect(70, 340, 440, 65, shaded=True)
    d.text(290, 367, "BAR n＋1：地址 bits 63:32", 19, "middle", True)
    d.text(290, 392, "不是另一个独立 BAR", 16, "middle")
    d.rect(520, 340, 440, 65, shaded=True)
    d.text(740, 367, "BAR n：地址 bits 31:4＋属性 bits 3:0", 19, "middle", True)
    d.text(740, 392, "本例低 DWORD＝0xF4000004", 16, "middle")

    d.text(70, 448, "本例 16 KB 探测：读回 0xFFFFFFFF_FFFFC004 → 清除属性位 → 取反加 1＝0x4000。", 18)
    d.text(70, 478, "分配后：BAR0 基地址＝0xF4000000，寄存器值＝0xF4000004。", 18, "start", True)
    d.text(70, 506, "VS 偏移 0x08 → PCI 域地址 0xF4000008。", 18, "start", True)
    d.save("10.2-pcie-bar-layout")


if __name__ == "__main__":
    config_space()
    bar_layout()
