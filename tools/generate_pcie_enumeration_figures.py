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


def _tint_hex(hex_color, ratio=0.14):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    tr = int(255 * (1 - ratio) + r * ratio)
    tg = int(255 * (1 - ratio) + g * ratio)
    tb = int(255 * (1 - ratio) + b * ratio)
    return f"#{tr:02x}{tg:02x}{tb:02x}"


class Drawing:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.svg = []
        self.image = Image.new("RGB", (width, height), "white")
        self.draw = ImageDraw.Draw(self.image)

    def rect(self, x, y, w, h, shaded=False, width=2, color=None, fill_color=None, fill_opacity=0.13, dashed=False):
        stroke = color if color else "currentColor"
        dash_attr = ' stroke-dasharray="7 5"' if dashed else ""
        if fill_color:
            fill = fill_color
            opacity = f' fill-opacity="{fill_opacity}"'
            pil_fill = _tint_hex(fill_color, fill_opacity)
        elif shaded:
            fill = stroke
            opacity = ' fill-opacity="0.08"'
            pil_fill = "#eef3f7"
        else:
            fill = "none"
            opacity = ""
            pil_fill = "white"
        self.svg.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
            f'fill="{fill}"{opacity} stroke="{stroke}" stroke-width="{width}"{dash_attr}/>'
        )
        self.draw.rounded_rectangle(
            (x, y, x + w, y + h), radius=6, fill=pil_fill,
            outline=color if color else "#263746", width=width
        )

    def line(self, x1, y1, x2, y2, width=2, color=None, dashed=False):
        stroke = color if color else "currentColor"
        dash_attr = ' stroke-dasharray="6 4"' if dashed else ""
        self.svg.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{stroke}" stroke-width="{width}"{dash_attr}/>'
        )
        self.draw.line((x1, y1, x2, y2), fill=color if color else "#263746", width=width)

    def text(self, x, y, value, size=20, anchor="start", bold=False, color=None):
        fill = color if color else "currentColor"
        self.svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(value)}</text>'
        )
        pil_anchor = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
        self.draw.text((x, y), value, font=font(size, bold), fill=color if color else "#172733", anchor=pil_anchor)

    def save(self, stem):
        source = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'style="max-width:{self.width}px;width:100%">\n'
            f'<title>{escape(stem)}</title>\n' + "\n".join(self.svg) + "\n</svg>\n"
        )
        (SVG_DIR / f"{stem}.svg").write_text(source, encoding="utf-8")
        self.image.save(PREVIEW_DIR / f"{stem}-preview.png")


def config_space():
    d = Drawing(1200, 760)
    d.text(600, 40, "每个 PCIe Function 的 4 KB 配置空间与 Type 0／Type 1 Header 对照", 26, "middle", True)
    d.text(600, 72, "偏移从该 Function 自身的 0x000 起算；前 256 B 保持传统 PCI 兼容，0x100 起扩展为 PCIe 专有空间", 17, "middle")

    # Top bar: 4 KB three-segment semantic layout
    d.text(50, 108, "1. 4 KB（4096 字节）三段区间账本", 20, "start", True)
    segs = [
        (250, "0x000～0x03F（64 B）", "标准配置头 Header", "所有设备固定偏移", "#2563eb"),
        (330, "0x040～0x0FF（192 B）", "传统 Capability 链表区", "PM / MSI-X / PCIe（由 0x34 串起）", "#d97706"),
        (520, "0x100～0xFFF（3840 B）", "Extended Capability 链表区", "AER(0x0001) / SR-IOV / 16GT 等（从 0x100 起）", "#7c3aed"),
    ]
    cur = 50
    for w, off_txt, title_txt, sub_txt, col in segs:
        d.rect(cur, 122, w, 98, color=col, fill_color=col, fill_opacity=0.13)
        d.text(cur + w / 2, 150, off_txt, 17, "middle", True, color=col)
        d.text(cur + w / 2, 180, title_txt, 17, "middle", True)
        d.text(cur + w / 2, 206, sub_txt, 13.5, "middle")
        cur += w

    # Bracket note for 256 B legacy PCI boundary
    d.line(50, 232, 630, 232, width=2, color="#475569")
    d.text(340, 252, "← 前 256 字节（0x00～0xFF）：传统 PCI 兼容布局 →", 14.5, "middle", True, color="#475569")
    d.line(636, 232, 1150, 232, width=2, color="#7c3aed")
    d.text(893, 252, "← PCIe 新增 3840 字节（需 ECAM 访问）→", 14.5, "middle", True, color="#7c3aed")

    # Bottom: Type 0 vs Type 1 Header comparison with semantic coloring
    d.text(50, 294, "2. 64 B 标准 Header 分叉：公共身份区（灰蓝）相同，资源与路由区（青绿 vs 紫色）各司其职", 19.5, "start", True)

    d.text(50, 328, "Type 0 Header：NVMe 62:00.0 等 Endpoint", 20, "start", True, color="#0d9488")
    d.text(630, 328, "Type 1 Header：Root Port 60:01.2 等桥设备", 20, "start", True, color="#7c3aed")

    # (offset, label, value_hint, row_color)
    left_rows = [
        ("0x00", "Vendor ID／Device ID", "0x1234 / 0x5678", "#475569"),
        ("0x04", "Command／Status", "Mem+ BusMaster+ / Cap=1", "#475569"),
        ("0x08", "Revision ID／Class Code", "Class=0x010802 (NVMe)", "#475569"),
        ("0x0E", "Header Type（低 7 位）", "0（普通 Endpoint）", "#2563eb"),
        ("0x10～0x24", "BAR0～BAR5（6×32位）", "BAR0+1=64位 16KB 窗口", "#0d9488"),
        ("0x2C", "Subsystem Vendor／ID", "板卡/子系统二级身份", "#0d9488"),
        ("0x30", "Expansion ROM Base", "可选启动固件 ROM 地址", "#0d9488"),
        ("0x34", "Capabilities Pointer", "指向 0x40 首节点", "#d97706"),
        ("0x3C", "Interrupt Line／Pin", "传统 INTx 兼容信息", "#475569"),
    ]
    right_rows = [
        ("0x00", "Vendor ID／Device ID", "桥芯片厂商与设备 ID", "#475569"),
        ("0x04", "Command／Status", "桥自身解码与主控使能", "#475569"),
        ("0x08", "Revision ID／Class Code", "0x060400 (PCI 桥类别)", "#475569"),
        ("0x0E", "Header Type（低 7 位）", "1（PCI-to-PCI 桥）", "#2563eb"),
        ("0x10／0x14", "BAR0／BAR1（仅 2 个）", "桥自身可选控制寄存器", "#0d9488"),
        ("0x18～0x1A", "Primary／Sec／Sub Bus", "0x60 / 0x62 / 0x62", "#7c3aed"),
        ("0x1C～0x33", "下游 I/O 与 Memory 窗口", "0xF4000000~0xF40FFFFF", "#7c3aed"),
        ("0x34", "Capabilities Pointer", "指向桥的 Capability 链", "#d97706"),
        ("0x3C／0x3E", "INTx 与 Bridge Control", "下游复位/转发控制位", "#7c3aed"),
    ]

    for base_x, border_col, rows in [(50, "#0d9488", left_rows), (630, "#7c3aed", right_rows)]:
        row_h = 38
        total_h = row_h * len(rows)
        d.rect(base_x, 342, 520, total_h, color=border_col, width=2)
        for i, (offset, label, hint, rcol) in enumerate(rows):
            ry = 342 + i * row_h
            # Row subtle semantic tint
            d.rect(base_x + 2, ry + 2, 516, row_h - 4, width=0, color=rcol, fill_color=rcol, fill_opacity=0.10)
            if i:
                d.line(base_x, ry, base_x + 520, ry, 1, color="#94a3b8")
            d.line(base_x + 108, ry, base_x + 108, ry + row_h, 1, color="#94a3b8")
            d.line(base_x + 312, ry, base_x + 312, ry + row_h, 1, color="#94a3b8")
            d.text(base_x + 54, ry + 25, offset, 15, "middle", True, color=rcol)
            d.text(base_x + 118, ry + 25, label, 14.5, "start", True)
            d.text(base_x + 322, ry + 25, hint, 13.5, "start", False, color=rcol)

    d.rect(50, 704, 1100, 40, color="#b91c1c", fill_color="#b91c1c", fill_opacity=0.10)
    d.text(600, 730, "易混红线：Header Type 0／1 是配置空间前 64 B 的寄存器排版；Type 0／1 Configuration TLP 是线上包路由类型，二者属于不同维度。", 16, "middle", True, color="#b91c1c")
    d.save("10.2-pcie-config-space")


def bar_layout():
    d = Drawing(1200, 720)
    d.text(600, 40, "Memory BAR：位段语义、硬件硬连线 0 与主实例 16 KB 探测／分配全过程", 25, "middle", True)
    d.text(600, 72, "同一组寄存器承担两次角色：探测阶段写全 1 读回地址掩码；分配阶段写回对齐后的窗口起点", 17, "middle")

    # Section 1: 32-bit BAR bitfield
    d.text(50, 114, "1. 低 32 位 Memory BAR 槽位位段（低 4 位为硬件只读属性，不是地址）", 19.5, "start", True)
    parts = [
        (600, "bits [31:4]（28 位）", "基地址高位 / 掩码区", "高位可写触发器，低位按窗口大小硬连线为 0", "#2563eb"),
        (150, "bit [3]", "Prefetchable", "0=不可预取（有副作用）\n1=可预取（无副作用）", "#d97706"),
        (190, "bits [2:1]", "地址宽度 Type", "00=32 位地址\n10=64 位（占两槽）", "#7c3aed"),
        (160, "bit [0]", "空间类型 Space", "0=Memory 空间\n1=I/O 空间（[31:2]）", "#0d9488"),
    ]
    x = 50
    for w, bits, name, note, col in parts:
        d.rect(x, 128, w, 110, color=col, fill_color=col, fill_opacity=0.13)
        d.text(x + w / 2, 155, bits, 16, "middle", True, color=col)
        d.text(x + w / 2, 182, name, 16.5, "middle", True)
        lines = note.split("\n")
        for j, line in enumerate(lines):
            d.text(x + w / 2, 206 + j * 20, line, 13, "middle")
        x += w

    # Section 2: Phase A - Probing (Write all 1s -> Read back mask)
    d.text(50, 282, "2. 探测阶段（__pci_read_base 写全 1 后读回）：硬件低 14 位硬连线为 0，直接暴露 16 KB 窗口", 19.5, "start", True, color="#d97706")
    # High DWORD (BAR1)
    d.rect(50, 298, 430, 86, color="#7c3aed", fill_color="#7c3aed", fill_opacity=0.12)
    d.text(265, 326, "BAR1（高 32 位，bits [63:32]）", 16, "middle", True, color="#7c3aed")
    d.text(265, 353, "读回：0xFFFFFFFF（全部 32 位均可写）", 16, "middle", True)
    d.text(265, 376, "64 位 BAR 占用相邻高槽位，不是独立 BAR", 13, "middle")

    # Low DWORD (BAR0) split into writable [31:14], hardwired-0 [13:4], attr [3:0]
    d.rect(490, 298, 290, 86, color="#2563eb", fill_color="#2563eb", fill_opacity=0.14)
    d.text(635, 326, "BAR0 bits [31:14]（可写）", 15.5, "middle", True, color="#2563eb")
    d.text(635, 353, "读回全 1：0xFFFFC___", 16, "middle", True)
    d.text(635, 376, "接收软件分配的窗口基址", 13, "middle")

    d.rect(780, 298, 220, 86, color="#b91c1c", fill_color="#b91c1c", fill_opacity=0.14)
    d.text(890, 326, "bits [13:4]（硬连线 0）", 15.5, "middle", True, color="#b91c1c")
    d.text(890, 353, "写 1 仍读 0：00...0", 16, "middle", True)
    d.text(890, 376, "锁定低 14 位＝16 KB 窗口", 13, "middle")

    d.rect(1000, 298, 150, 86, color="#0d9488", fill_color="#0d9488", fill_opacity=0.14)
    d.text(1075, 326, "bits [3:0]", 15.5, "middle", True, color="#0d9488")
    d.text(1075, 353, "0x4 (0100b)", 16, "middle", True)
    d.text(1075, 376, "64位 非预取 Mem", 13, "middle")

    # Formula bar for Phase A
    d.rect(50, 396, 1100, 56, color="#d97706", fill_color="#d97706", fill_opacity=0.10)
    d.text(600, 420, "清低 4 位属性得 64 位地址掩码 0xFFFFFFFF_FFFFC000  →  取反加 1：~0xFFFFFFFF_FFFFC000 + 1 = 0x4000 = 16,384 B（16 KB）", 16, "middle", True, color="#d97706")
    d.text(600, 444, "最低可写位为 bit 14（2¹⁴ = 16 KB），因此该 BAR 的分配基地址天然必须按 16 KB 对齐（低 14 位必为 0）", 14.5, "middle")

    # Section 3: Phase B - Assignment writeback
    d.text(50, 492, "3. 分配写回阶段（pci_std_update_resource 写入基址 0x00000000_F4000000）：窗口正式生效", 19.5, "start", True, color="#15803d")
    d.rect(50, 508, 430, 80, color="#7c3aed", fill_color="#7c3aed", fill_opacity=0.10)
    d.text(265, 536, "BAR1 写回：0x00000000", 18, "middle", True, color="#7c3aed")
    d.text(265, 566, "PCI 域 64 位基地址高 32 位 [63:32]", 14.5, "middle")

    d.rect(490, 508, 660, 80, color="#15803d", fill_color="#15803d", fill_opacity=0.12)
    d.text(820, 536, "BAR0 写回：0xF4000004（基地址 0xF4000000 ＋ 只读属性 0x4）", 18, "middle", True, color="#15803d")
    d.text(820, 566, "低 4 位硬件只读保留原值 0x4；有效 MMIO 窗口为 [0xF4000000, 0xF4003FFF]", 14.5, "middle")

    # Bottom bridge to 10.1 VS register
    d.rect(50, 606, 1100, 92, color="#2563eb", fill_color="#2563eb", fill_opacity=0.10)
    d.text(600, 636, "衔接 10.1 事务页：NVMe 的 VS 寄存器在窗口偏移 0x08 处  →  PCI 域目标地址 = 0xF4000000 + 0x08 = 0xF4000008", 17.5, "middle", True, color="#2563eb")
    d.text(600, 668, "软件铁律：BAR 原始值（PCI 域总线地址）≠ CPU 物理资源地址 ≠ 内核虚拟地址；驱动应经 pci_resource_start() 与 pci_iomap() 访问", 15.5, "middle", True)
    d.save("10.2-pcie-bar-layout")


def bridge_window():
    d = Drawing(1200, 700)
    d.text(600, 40, "两层地址过滤：BAR0 必须完整落入上游桥的 1 MB Memory 窗口", 26, "middle", True)
    d.text(600, 72, "Type 1 桥的 Memory Base／Limit 按 1 MB 粒度编码；地址先过桥窗口，再过设备 BAR 译码", 17, "middle")

    # Outer: Host Bridge available memory resource
    d.rect(45, 108, 1110, 515, color="#475569", fill_color="#475569", fill_opacity=0.07)
    d.text(72, 140, "① 主控（Host Bridge）提供的可用 PCI Memory 地址池", 20, "start", True, color="#475569")
    d.text(72, 168, "来源：固件 ACPI 或设备树 ranges 属性，例如 0xF0000000～0xF7FFFFFF（教学示意范围）", 15, "start")

    # Middle: Root Port Memory Base/Limit (1 MB granularity)
    d.rect(90, 192, 720, 398, color="#7c3aed", fill_color="#7c3aed", fill_opacity=0.10)
    d.text(118, 224, "② Root Port 60:01.2 的桥转发窗口（Type 1：0x20 Base / 0x22 Limit）", 19, "start", True, color="#7c3aed")
    d.text(118, 254, "教学窗口：0xF4000000～0xF40FFFFF（1 MB，对应 1 MB 硬件对齐粒度）", 16.5, "start", True)
    d.text(118, 282, "桥硬件判断：Base ≤ 目标地址 ≤ Limit 时，才把 Memory TLP 转发到下游 Bus 0x62", 14.5, "start")

    # Inner: NVMe BAR0
    d.rect(135, 306, 630, 130, color="#0d9488", fill_color="#0d9488", fill_opacity=0.13)
    d.text(450, 338, "③ NVMe 62:00.0 的 BAR0 窗口（16 KB）", 19.5, "middle", True, color="#0d9488")
    d.text(450, 368, "0xF4000000～0xF4003FFF（完整包含于 1 MB 桥窗口内）", 16.5, "middle", True)
    d.text(450, 398, "设备硬件判断：Command.Mem=1 且地址落入 BAR0 时，由 NVMe 认领响应", 14.5, "middle")
    d.text(450, 424, "（桥窗口内其余 0xF4004000～0xF40FFFFF 暂未分配给下游设备）", 13.5, "middle")

    # Green HIT box inside BAR0
    d.rect(185, 464, 530, 96, color="#15803d", fill_color="#15803d", fill_opacity=0.15)
    d.text(450, 494, "【放行并命中】VS 寄存器 0xF4000008", 19, "middle", True, color="#15803d")
    d.text(450, 522, "步骤 1：落入桥窗口 [0xF4000000, 0xF40FFFFF] → Root Port 转发", 14.5, "middle")
    d.text(450, 546, "步骤 2：落入 BAR0 [0xF4000000, 0xF4003FFF] → NVMe 返回 VS 值", 14.5, "middle")

    # Arrow from BAR0 to HIT
    d.line(450, 436, 450, 462, width=2, color="#15803d")

    # Right side: Red MISS box outside Bridge Window
    d.rect(840, 252, 290, 240, color="#b91c1c", fill_color="#b91c1c", fill_opacity=0.13, dashed=True)
    d.text(985, 288, "【桥窗外拦截】0xF5000000", 17.5, "middle", True, color="#b91c1c")
    d.text(985, 322, "在主控资源池内，但", 15.5, "middle")
    d.text(985, 348, "不在 0xF4000000～0xF40FFFFF", 15.5, "middle", True, color="#b91c1c")
    d.text(985, 384, "→ Root Port 60:01.2", 15.5, "middle", True)
    d.text(985, 410, "不向 Bus 0x62 转发该请求", 15.5, "middle", True, color="#b91c1c")
    d.text(985, 450, "（注：桥未配置或窗口不足时，", 13.5, "middle")
    d.text(985, 472, "pci_enable_resources 返回 -EINVAL）", 13.5, "middle")

    d.text(600, 662, "Linux v6.6 分工：setup-bus.c 汇总并配置桥窗口（pci_setup_bridge_mmio），setup-res.c 将资源写回 BAR（pci_std_update_resource）。", 15.5, "middle", True)
    d.save("10.2-pcie-bridge-window")


def ecam_mapping():
    d = Drawing(1200, 740)
    d.text(600, 42, "ECAM：把 256 MB 物理内存窗口映射为整棵树的 4 KB 配置空间", 27, "middle", True)
    d.text(600, 76, "CPU 读写计算出的 MMIO 地址，RC 自动将其拆解并转成发往目标 BDF 的配置事务", 18, "middle")

    # Part 1: 256 MB Address Bitfield Layout with semantic colors
    d.text(45, 118, "1. ECAM 地址位段账本：访问地址 = ECAM_Base + 窗口内 28 位偏移（共 256 MB）", 21, "start", True)
    fields = [
        (260, "高位平台基址", "ECAM_Base", "ACPI MCFG 或设备树 ranges", "#475569"),
        (210, "bits [27:20]（8 位）", "Bus（0～255）", "1 MB／Bus（Bus << 20）", "#2563eb"),
        (210, "bits [19:15]（5 位）", "Device（0～31）", "32 KB／Dev（Dev << 15）", "#0d9488"),
        (210, "bits [14:12]（3 位）", "Function（0～7）", "4 KB／Func（Func << 12）", "#d97706"),
        (220, "bits [11:0]（12 位）", "寄存器偏移（0～4095）", "4 KB 配置空间内字节偏移", "#7c3aed"),
    ]
    x = 45
    for w, bits, name, note, col in fields:
        d.rect(x, 136, w, 108, shaded=True, color=col, fill_color=col)
        d.text(x + w / 2, 164, bits, 16, "middle", True, color=col)
        d.text(x + w / 2, 194, name, 18, "middle", True)
        d.text(x + w / 2, 224, note, 14, "middle")
        x += w

    # Part 2: Main instance substitution
    d.rect(45, 260, 1110, 62, shaded=True, color="#2563eb", fill_color="#2563eb")
    d.text(65, 298, "主实例代入（读 0000:62:00.0 的偏移 0x00）：偏移 = (0x62 << 20) | (0 << 15) | (0 << 12) | 0x00 = 0x06200000", 19, "start", True, color="#2563eb")

    # Part 3: Round-trip execution flow
    d.text(45, 364, "2. 一次配置读的软硬件往返路径（读取 NVMe 的 Vendor ID／Device ID）", 21, "start", True)

    d.rect(45, 386, 330, 260, shaded=True, color="#2563eb", fill_color="#2563eb")
    d.text(210, 422, "① CPU／Linux PCI Core", 21, "middle", True, color="#2563eb")
    d.text(210, 460, "pci_bus_read_config_dword()", 18, "middle")
    d.rect(70, 485, 280, 72, shaded=False, width=2, color="#2563eb")
    d.text(210, 515, "读 MMIO 地址：", 17, "middle")
    d.text(210, 543, "ECAM_Base + 0x06200000", 18, "middle", True, color="#2563eb")
    d.text(210, 595, "对 CPU 只是一次普通内存读", 16, "middle")
    d.text(210, 623, "（devfn 打包 Device 0 与 Function 0）", 15, "middle")

    d.rect(435, 386, 330, 260, shaded=True, color="#d97706", fill_color="#d97706")
    d.text(600, 422, "② 主桥／RC 与 Root Port", 21, "middle", True, color="#d97706")
    d.text(600, 460, "硬件解码偏移 0x06200000", 18, "middle")
    d.rect(460, 485, 280, 72, shaded=False, width=2, color="#d97706")
    d.text(600, 515, "生成配置读请求 TLP", 18, "middle", True, color="#d97706")
    d.text(600, 543, "目标 BDF＝62:00.0，偏移＝0x00", 16, "middle")
    d.text(600, 595, "Root Port 60:01.2 见目标 Bus＝0x62", 16, "middle")
    d.text(600, 623, "将 Type 1 转成 Type 0 发往下游链路", 15, "middle", True)

    d.rect(825, 386, 330, 260, shaded=True, color="#15803d", fill_color="#15803d")
    d.text(990, 422, "③ 目标 Function（62:00.0）", 21, "middle", True, color="#15803d")
    d.text(990, 460, "命中自身 4 KB 配置空间 0x00", 18, "middle")
    d.rect(850, 485, 280, 72, shaded=False, width=2, color="#15803d")
    d.text(990, 515, "低 16 位 Vendor ID＝0x1234", 17, "middle")
    d.text(990, 543, "高 16 位 Device ID＝0x5678", 17, "middle")
    d.text(990, 595, "返回 Completion TLP：", 17, "middle")
    d.text(990, 625, "32 位读回值＝0x56781234", 20, "middle", True, color="#15803d")

    d.text(405, 515, "→", 32, "middle", True, color="#d97706")
    d.text(795, 515, "→", 32, "middle", True, color="#15803d")

    d.text(600, 684, "若目标 BDF 上无设备应答，RC 完成超时／Unsupported Request 处理并向 CPU 返回全 1（0xFFFFFFFF）。", 17, "middle", True, color="#b91c1c")
    d.text(600, 714, "依据：PCIe ECAM 28 位偏移映射与 Linux v6.6 配置访问接口；本图设备 ID 与返回值均为教学构造。", 16, "middle")
    d.save("10.2-pcie-ecam-mapping")


def linux_objects():
    d = Drawing(1200, 760)
    d.text(600, 42, "Linux 扫描：四类内核对象关系与设备发布的三个时点", 28, "middle", True)
    d.text(600, 76, "边扫描边建对象（match_driver=false），全树资源就绪后才统一触发驱动匹配", 19, "middle")

    d.text(45, 126, "内核对象与父子树关系", 23, "start", True)
    d.rect(45, 155, 510, 100, shaded=True, color="#475569", fill_color="#475569")
    d.text(300, 190, "pci_host_bridge（主桥对象）", 22, "middle", True)
    d.text(300, 224, "保存 ECAM 配置访问操作（pci_ops）／总线号／地址窗口", 16, "middle")
    d.text(300, 292, "↓", 28, "middle", True, color="#2563eb")
    d.rect(75, 320, 450, 90, shaded=True, color="#2563eb", fill_color="#2563eb")
    d.text(300, 353, "pci_bus：0000:60（根总线）", 22, "middle", True, color="#2563eb")
    d.text(300, 385, "从 Bus 0x60 开始按 BDF 扫描", 17, "middle")
    d.text(300, 444, "↓ 扫出 Root Port 60:01.2（Header Type=1，桥）", 18, "middle", True, color="#7c3aed")
    d.rect(75, 475, 450, 95, shaded=True, color="#7c3aed", fill_color="#7c3aed")
    d.text(300, 508, "子 pci_bus：0000:62", 22, "middle", True, color="#7c3aed")
    d.text(300, 541, "桥寄存器：Primary=0x60，Secondary=Subordinate=0x62", 16, "middle")
    d.text(300, 604, "↓ Type 1 转 Type 0 扫出 NVMe 62:00.0", 18, "middle", True, color="#0d9488")
    d.rect(75, 630, 450, 92, shaded=True, color="#0d9488", fill_color="#0d9488")
    d.text(300, 661, "pci_dev (62:00.0) ＋ struct resource", 21, "middle", True, color="#0d9488")
    d.text(300, 695, "BAR0：0xF4000000～0xF4003FFF（16 KB）", 17, "middle")

    d.text(640, 126, "单个 pci_dev 从发现到匹配驱动的三个时点", 23, "start", True)
    events = [
        ("时点 1：扫描并创建对象", "pci_scan_device()", "读 0x00 得有效 ID → 分配 pci_dev → 探测 Header 与 BAR 大小", "#2563eb"),
        ("时点 2：入模型但拦住驱动", "pci_device_add()", "初始化 Capability，调 device_add()；保持 match_driver = false！", "#d97706"),
        ("时点 3：资源就绪后统一匹配", "pci_bus_add_devices()", "全树资源写回后，设 match_driver=true 并调 device_attach()", "#15803d"),
    ]
    for i, (title, fn, desc, col) in enumerate(events):
        y = 165 + i * 165
        d.rect(640, y, 520, 135, shaded=True, color=col, fill_color=col)
        d.text(665, y + 34, title, 21, "start", True, color=col)
        d.text(665, y + 68, fn, 19, "start", True)
        d.text(665, y + 102, desc, 15.5)
        if i < 2:
            d.text(900, y + 152, "↓", 25, "middle", True, color=col)
    d.rect(640, 655, 520, 67, shaded=True, color="#b91c1c", fill_color="#b91c1c")
    d.text(900, 695, "设计铁律：树未扫完、BAR 未分配前绝不触发驱动 probe()", 18, "middle", True, color="#b91c1c")
    d.save("10.2-pcie-linux-objects")


def verify_cross_check():
    d = Drawing(1200, 720)
    d.text(600, 40, "同一台 NVMe（0000:62:00.0）的三层只读观察面与数据来源", 26, "middle", True)
    d.text(600, 72, "三种工具不是互相重复，而是分别读取硬件配置空间、内核资源账本与本地 ID 数据库", 17, "middle")

    # Layer 1: Sources (Top row, 3 boxes)
    d.text(50, 112, "1. 数据真源层（每条字段来自不同层级，排障时切勿混为一谈）", 19.5, "start", True)

    d.rect(50, 128, 360, 126, color="#2563eb", fill_color="#2563eb", fill_opacity=0.12)
    d.text(230, 156, "真源 A：硬件 4 KB 配置空间", 18, "middle", True, color="#2563eb")
    d.text(230, 184, "经 sysfs .../config → 内核 ECAM 读写", 14.5, "middle")
    d.text(230, 212, "0x00=56781234 | 0x04=0006", 14.5, "middle", True)
    d.text(230, 238, "0x10=f4000004 | 0x34=40", 14.5, "middle", True)

    d.rect(430, 128, 360, 126, color="#7c3aed", fill_color="#7c3aed", fill_opacity=0.12)
    d.text(610, 156, "真源 B：Linux 内核运行态与资源树", 18, "middle", True, color="#7c3aed")
    d.text(610, 184, "pci_dev->resource[] / driver / NUMA", 14.5, "middle")
    d.text(610, 212, "start=0xf4000000 end=0xf4003fff", 14.5, "middle", True)
    d.text(610, 238, "flags=0x140204 | driver=nvme", 14.5, "middle", True)

    d.rect(810, 128, 340, 126, color="#d97706", fill_color="#d97706", fill_opacity=0.12)
    d.text(980, 156, "真源 C：用户态本地 pci.ids 数据库", 18, "middle", True, color="#d97706")
    d.text(980, 184, "仅按 16 位数值查表翻译成可读名称", 14.5, "middle")
    d.text(980, 212, "[1234:5678] → 厂商／设备英文名", 14.5, "middle", True)
    d.text(980, 238, "（硬件配置空间里不存厂商字符串）", 14, "middle")

    # Flow lines down (x=275 avoids crossing left section heading)
    d.line(275, 254, 275, 344, width=2, color="#2563eb")
    d.line(610, 254, 610, 344, width=2, color="#7c3aed")
    d.line(980, 254, 980, 344, width=2, color="#d97706")
    # Cross arrows into lspci (right box)
    d.line(275, 276, 940, 276, width=2, color="#2563eb", dashed=True)
    d.line(940, 276, 940, 344, width=2, color="#2563eb", dashed=True)
    d.line(610, 294, 960, 294, width=2, color="#7c3aed", dashed=True)
    d.line(960, 294, 960, 344, width=2, color="#7c3aed", dashed=True)

    # Layer 2: Three Tools (Middle row)
    d.text(50, 332, "2. 三类只读工具视图", 18, "start", True)

    d.rect(50, 344, 350, 208, color="#0d9488", fill_color="#0d9488", fill_opacity=0.12)
    d.text(225, 372, "工具 ①：setpci（原始寄存器）", 18, "middle", True, color="#0d9488")
    d.text(225, 400, "setpci -s 0000:62:00.0 10.l", 14.5, "middle", True)
    d.text(225, 428, "输出：f4000004（小端原始 DWORD）", 14.5, "middle")
    d.text(225, 456, "强项：按偏移精核原始比特位", 14, "middle")
    d.text(225, 484, "局限：单读 10.l 看不出 16 KB 长度", 14, "middle", True, color="#b91c1c")
    d.text(225, 512, "仅靠：真源 A（硬件配置空间）", 13.5, "middle", True, color="#2563eb")
    d.text(225, 538, "红线：只读！严禁对在用 BAR 写全 1", 13.5, "middle", True, color="#b91c1c")

    d.rect(425, 344, 350, 208, color="#7c3aed", fill_color="#7c3aed", fill_opacity=0.12)
    d.text(600, 372, "工具 ②：sysfs resource（内核账本）", 18, "middle", True, color="#7c3aed")
    d.text(600, 400, "cat .../0000:62:00.0/resource", 14.5, "middle", True)
    d.text(600, 428, "第 1 行：0xf4000000 0xf4003fff 0x140204", 13.5, "middle")
    d.text(600, 456, "第 2 行：全 0（被 64 位 BAR0 占用）", 14, "middle")
    d.text(600, 484, "强项：end-start+1 = 0x4000（16 KB）", 14, "middle", True, color="#15803d")
    d.text(600, 512, "仅靠：真源 B（resource_show 导出）", 13.5, "middle", True, color="#7c3aed")
    d.text(600, 538, "局限：不是 4 KB 配置空间原始转储", 13.5, "middle")

    d.rect(800, 344, 350, 208, color="#2563eb", fill_color="#2563eb", fill_opacity=0.12)
    d.text(975, 372, "工具 ③：lspci -D -nnvv（全景解码）", 18, "middle", True, color="#2563eb")
    d.text(975, 400, "lspci -D -s 0000:62:00.0 -nnvv", 14.5, "middle", True)
    d.text(975, 428, "汇总：身份 + Control + Region 0 + Cap", 14, "middle")
    d.text(975, 456, "同时汇合：真源 A + 真源 B + 真源 C", 14, "middle", True, color="#2563eb")
    d.text(975, 484, "强项：一屏看全配置、大小与驱动名", 14, "middle", True, color="#15803d")
    d.text(975, 512, "注意：多域主机必加 -D 与完整 Domain", 13.5, "middle", True, color="#d97706")
    d.text(975, 538, "局限：不能证明业务 DMA 已成功", 13.5, "middle")

    # Bottom cross-check banner
    d.rect(50, 578, 1100, 116, color="#15803d", fill_color="#15803d", fill_opacity=0.11)
    d.text(600, 610, "主实例 0000:62:00.0 交叉闭环验证（三份输出同时对上才算扎实）", 18.5, "middle", True, color="#15803d")
    d.text(600, 642, "身份闭环：setpci 00.l = 56781234（小端）  →  lspci 首行 [1234:5678]  →  sysfs vendor/device", 15, "middle", True)
    d.text(600, 672, "BAR0 闭环：setpci 10.l = f4000004（清低4位得0xf4000000）  →  resource 行0 [0xf4000000..0xf4003fff]  →  lspci Region 0 [size=16K]", 14.5, "middle", True)
    d.save("10.2-pcie-verify-cross-check")


if __name__ == "__main__":
    config_space()
    bar_layout()
    ecam_mapping()
    linux_objects()
    bridge_window()
    verify_cross_check()
