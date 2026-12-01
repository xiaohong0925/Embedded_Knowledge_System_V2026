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


def ecam_mapping():
    d = Drawing(1200, 680)
    d.text(600, 42, "ECAM：BDF＋配置偏移怎样定位一个 Function", 28, "middle", True)
    d.text(600, 76, "配置窗口位置与 BAR 地址是两件事；本图只跟随一次 Vendor ID／Device ID 读取", 18, "middle")

    d.rect(45, 115, 300, 420, shaded=True)
    d.text(195, 150, "软件输入", 23, "middle", True)
    inputs = ["Domain＝0000", "Bus＝0x62", "Device＝0x00", "Function＝0x0", "配置偏移＝0x00"]
    for i, label in enumerate(inputs):
        d.rect(70, 185 + i * 58, 250, 44, shaded=False, width=1)
        d.text(195, 213 + i * 58, label, 18, "middle")
    d.text(195, 500, "devfn 打包 Device／Function", 16, "middle")

    d.rect(450, 115, 300, 420, shaded=True)
    d.text(600, 150, "主控与 RC", 23, "middle", True)
    d.text(600, 196, "pci_bus_read_config_dword()", 17, "middle")
    d.text(600, 230, "按主控提供的操作进入配置窗口", 17, "middle")
    d.rect(480, 270, 240, 105, shaded=False, width=1)
    d.text(600, 305, "ECAM 或平台等效接口", 19, "middle", True)
    d.text(600, 338, "基址与位段布局由平台确定", 16, "middle")
    d.text(600, 421, "RC → Root Port 60:01.2", 19, "middle", True)
    d.text(600, 459, "按 Secondary／Subordinate 路由", 16, "middle")

    d.rect(855, 115, 300, 420, shaded=True)
    d.text(1005, 150, "目标 Function", 23, "middle", True)
    d.text(1005, 197, "NVMe 62:00.0", 22, "middle", True)
    d.rect(885, 235, 240, 130, shaded=False, width=1)
    d.text(1005, 270, "配置空间偏移 0x00", 19, "middle", True)
    d.text(1005, 304, "Vendor ID＝0x1234", 18, "middle")
    d.text(1005, 335, "Device ID＝0x5678", 18, "middle")
    d.text(1005, 411, "Completion 返回", 19, "middle", True)
    d.text(1005, 455, "0x56781234", 25, "middle", True)

    d.text(395, 323, "→", 34, "middle", True)
    d.text(805, 323, "→", 34, "middle", True)
    d.text(600, 575, "偏移从目标 Function 的配置空间起算；ECAM 窗口偏移是主控定位输入，二者不要混称。", 19, "middle")
    d.text(600, 622, "依据：AMD PG194 ECAM 说明与 Linux v6.6 配置访问接口；当前设备与返回值均为教学构造。", 17, "middle")
    d.save("10.2-pcie-ecam-mapping")


def linux_objects():
    d = Drawing(1200, 760)
    d.text(600, 42, "Linux 扫描：对象关系与设备发布的三个时点", 28, "middle", True)
    d.text(600, 76, "对象建立、资源处理和驱动匹配是不同阶段", 19, "middle")

    d.text(45, 126, "对象与父子关系", 23, "start", True)
    d.rect(45, 155, 510, 100, shaded=True)
    d.text(300, 190, "pci_host_bridge", 23, "middle", True)
    d.text(300, 224, "配置访问操作／总线号／资源窗口", 17, "middle")
    d.text(300, 292, "↓", 28, "middle", True)
    d.rect(75, 320, 450, 90, shaded=False)
    d.text(300, 353, "pci_bus：0000:60", 22, "middle", True)
    d.text(300, 385, "根总线", 17, "middle")
    d.text(300, 444, "↓ 发现 Root Port 60:01.2", 19, "middle")
    d.rect(75, 475, 450, 95, shaded=True)
    d.text(300, 508, "pci_bus：0000:62", 22, "middle", True)
    d.text(300, 541, "Secondary＝Subordinate＝0x62", 17, "middle")
    d.text(300, 604, "↓ 发现 NVMe 62:00.0", 19, "middle")
    d.rect(75, 630, 450, 92, shaded=False)
    d.text(300, 661, "pci_dev＋struct resource", 21, "middle", True)
    d.text(300, 695, "BAR0：0xF4000000～0xF4003FFF", 17, "middle")

    d.text(650, 126, "时间与状态变化", 23, "start", True)
    events = [
        ("时点 1：发现对象", "pci_scan_device()", "分配并初始化 pci_dev，读取 ID／Header／BAR"),
        ("时点 2：加入设备模型", "pci_device_add()", "初始化 Capability，device_add()；match_driver=false"),
        ("时点 3：发布并尝试匹配", "pci_bus_add_devices()", "资源处理后创建 sysfs，设置匹配条件并调用 device_attach()"),
    ]
    for i, (title, fn, desc) in enumerate(events):
        y = 165 + i * 165
        d.rect(640, y, 520, 135, shaded=i != 1)
        d.text(665, y + 34, title, 21, "start", True)
        d.text(665, y + 68, fn, 19)
        d.text(665, y + 102, desc, 16)
        if i < 2:
            d.text(900, y + 150, "↓", 25, "middle", True)
    d.rect(640, 655, 520, 67, shaded=True)
    d.text(900, 695, "加入设备模型 ≠ 资源已分配 ≠ 驱动已绑定", 18, "middle", True)
    d.save("10.2-pcie-linux-objects")


def bridge_window():
    d = Drawing(1200, 680)
    d.text(600, 42, "Memory 请求只有在每层地址检查通过后才向下游转发", 28, "middle", True)
    d.text(600, 76, "BAR 没有与其他设备冲突，并不等于上游桥一定会转发", 19, "middle")

    d.rect(45, 115, 1110, 470, shaded=True)
    d.text(75, 150, "主控提供的可用 Memory 资源", 22, "start", True)
    d.text(75, 182, "由固件、主控和平台资源树确定", 17)

    d.rect(145, 205, 910, 275, shaded=False)
    d.text(175, 240, "Root Port 60:01.2 的 Memory Base／Limit", 22, "start", True)
    d.text(175, 274, "教学窗口：0xF4000000～0xF40FFFFF", 20)
    d.text(175, 306, "目标地址落在窗口内，才进入该桥的下游", 17)

    d.rect(270, 320, 660, 80, shaded=True)
    d.text(600, 351, "NVMe BAR0：0xF4000000～0xF4003FFF", 21, "middle", True)
    d.text(600, 382, "16 KB；BAR0 完整包含在桥窗口内", 17, "middle")

    d.rect(400, 420, 400, 50, shaded=False)
    d.text(600, 451, "VS 地址＝BAR0＋0x08＝0xF4000008", 18, "middle", True)

    d.rect(835, 505, 300, 60, shaded=True)
    d.text(985, 532, "0xF5000000：桥窗外，不转发", 17, "middle", True)
    d.text(985, 555, "仍在主控资源范围内，仅作对照", 14, "middle")

    d.text(600, 640, "桥窗口数值为本页教学构造；实际 Base／Limit 编码和窗口粒度按规范及当前平台核对。", 17, "middle")
    d.save("10.2-pcie-bridge-window")


if __name__ == "__main__":
    config_space()
    bar_layout()
    ecam_mapping()
    linux_objects()
    bridge_window()
