# -*- coding: utf-8 -*-
"""生成 B-D.10.3《PCIe Linux 驱动与 DMA》的两张 6 色语义 SVG 与 PNG 预览。

用法：
    python tools/generate_pcie_driver_dma_figures.py

产物：
    docs/B. 总线协议/D. 专用网络总线/svg/10.3-pcie-probe-lifecycle.svg
    docs/B. 总线协议/D. 专用网络总线/svg/10.3-pcie-dma-cache-coherence.svg
    reviews/evidence/B-D.10/10.3-pcie-probe-lifecycle-preview.png
    reviews/evidence/B-D.10/10.3-pcie-dma-cache-coherence-preview.png

图内文字全部使用 Windows 安全字符（→ ↓ ↑ 【】 ① ② 等），
禁止 ✓ ✕ ↔ 一类在 msyh.ttc 下可能缺字的符号。
"""

from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SVG_DIR = ROOT / "docs/B. 总线协议/D. 专用网络总线/svg"
PREVIEW_DIR = ROOT / "reviews/evidence/B-D.10"
SVG_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

# 6 色语义色板 + 辅色灰蓝
BLUE = "#2563eb"    # 主路径 / CPU 侧 / 正常控制流
TEAL = "#0d9488"    # Endpoint NVMe / BAR 窗口 / 设备 DMA 视角
AMBER = "#d97706"   # 硬件状态切换 / 写缓冲 / 所有权移交 / 中间动作
PURPLE = "#7c3aed"  # 内核对象 / MSI-X 向量表 / Coherent 区域
GREEN = "#15803d"   # 激活完成 / 同步闭环成功 / 命中放行
RED = "#b91c1c"     # 缺失导致失败 / 脏数据冲突 / 安全红线
SLATE = "#475569"   # 公共基座 / DRAM 物理内存

FONT_FAMILY = "system-ui, 'Microsoft YaHei', 'Segoe UI', sans-serif"
LIGHT_TEXT = "#1f2328"
DARK_TEXT = "#e6edf3"
PIL_TEXT = "#172733"

OVERFLOW = []


@lru_cache(maxsize=None)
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


def measure(value, size, bold=False):
    return font(size, bold).getlength(value)


def _tint_hex(hex_color, ratio=0.14):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    tr = int(255 * (1 - ratio) + r * ratio)
    tg = int(255 * (1 - ratio) + g * ratio)
    tb = int(255 * (1 - ratio) + b * ratio)
    return f"#{tr:02x}{tg:02x}{tb:02x}"


class Drawing:
    def __init__(self, width, height, name=""):
        self.width = width
        self.height = height
        self.name = name
        self.svg = []
        self.image = Image.new("RGB", (width, height), "white")
        self.draw = ImageDraw.Draw(self.image)

    # ---------- 基础图元 ----------
    def rect(self, x, y, w, h, color=None, fill_color=None, fill_opacity=0.12,
             width=2, dashed=False, radius=6):
        stroke = color if color else "currentColor"
        dash_attr = ' stroke-dasharray="7 5"' if dashed else ""
        if fill_color:
            fill = fill_color
            opacity = f' fill-opacity="{fill_opacity}"'
            pil_fill = _tint_hex(fill_color, fill_opacity)
        else:
            fill = "none"
            opacity = ""
            pil_fill = None
        self.svg.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
            f'fill="{fill}"{opacity} stroke="{stroke}" stroke-width="{width}"{dash_attr}/>'
        )
        pil_stroke = color if color else PIL_TEXT
        if pil_fill is not None:
            self.draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=pil_fill)
        if dashed:
            self._pil_dashed_rect(x, y, w, h, pil_stroke, width)
        else:
            self.draw.rounded_rectangle(
                (x, y, x + w, y + h), radius=radius, outline=pil_stroke, width=width
            )

    def _pil_dashed_line(self, x1, y1, x2, y2, fill, width, dash=7, gap=5):
        total = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if total == 0:
            return
        ux, uy = (x2 - x1) / total, (y2 - y1) / total
        pos = 0.0
        while pos < total:
            end = min(pos + dash, total)
            self.draw.line(
                (x1 + ux * pos, y1 + uy * pos, x1 + ux * end, y1 + uy * end),
                fill=fill, width=width,
            )
            pos += dash + gap

    def _pil_dashed_rect(self, x, y, w, h, fill, width):
        self._pil_dashed_line(x, y, x + w, y, fill, width)
        self._pil_dashed_line(x + w, y, x + w, y + h, fill, width)
        self._pil_dashed_line(x + w, y + h, x, y + h, fill, width)
        self._pil_dashed_line(x, y + h, x, y, fill, width)

    def line(self, x1, y1, x2, y2, width=2, color=None, dashed=False):
        stroke = color if color else "currentColor"
        dash_attr = ' stroke-dasharray="6 4"' if dashed else ""
        self.svg.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{stroke}" stroke-width="{width}"{dash_attr}/>'
        )
        pil_stroke = color if color else PIL_TEXT
        if dashed:
            self._pil_dashed_line(x1, y1, x2, y2, pil_stroke, width, dash=6, gap=4)
        else:
            self.draw.line((x1, y1, x2, y2), fill=pil_stroke, width=width)

    def arrow(self, x1, y1, x2, y2, width=2, color=None, head=8):
        stroke = color if color else "currentColor"
        pil_stroke = color if color else PIL_TEXT
        total = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if total == 0:
            return
        ux, uy = (x2 - x1) / total, (y2 - y1) / total
        bx, by = x2 - ux * head, y2 - uy * head
        px, py = -uy, ux
        half = head * 0.55
        pts = [
            (x2, y2),
            (bx + px * half, by + py * half),
            (bx - px * half, by - py * half),
        ]
        self.svg.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{bx:.1f}" y2="{by:.1f}" '
            f'stroke="{stroke}" stroke-width="{width}"/>'
        )
        pts_txt = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
        self.svg.append(f'<polygon points="{pts_txt}" fill="{stroke}"/>')
        self.draw.line((x1, y1, bx, by), fill=pil_stroke, width=width)
        self.draw.polygon(pts, fill=pil_stroke)

    def text(self, x, y, value, size=20, anchor="start", bold=False, color=None, max_width=None):
        fill = color if color else "currentColor"
        self.svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(value)}</text>'
        )
        pil_anchor = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
        self.draw.text(
            (x, y), value, font=font(size, bold),
            fill=color if color else PIL_TEXT, anchor=pil_anchor,
        )
        if max_width is not None:
            got = measure(value, size, bold)
            if got > max_width:
                OVERFLOW.append((self.name, value, round(got, 1), max_width))

    # ---------- 输出 ----------
    def save(self, stem):
        source = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'style="max-width:{self.width}px;width:100%" font-family="{FONT_FAMILY}">\n'
            f'<title>{escape(stem)}</title>\n'
            f'<style>svg{{color:{LIGHT_TEXT}}}'
            f'@media(prefers-color-scheme:dark){{svg{{color:{DARK_TEXT}}}}}</style>\n'
            + "\n".join(self.svg)
            + "\n</svg>\n"
        )
        (SVG_DIR / f"{stem}.svg").write_text(source, encoding="utf-8")
        self.image.save(PREVIEW_DIR / f"{stem}-preview.png")


def probe_lifecycle():
    d = Drawing(1120, 960, "probe-lifecycle")

    d.text(560, 40, "probe() 的 7 步硬件依赖链与 remove() 的逆序清理", 26, "middle", True, max_width=1030)
    d.text(560, 70, "每一步只负责打开一个硬件状态：漏掉某一步时，前面的状态照常生效，故障表现为「局部正常、整体不动」",
           16, "middle", max_width=1030)

    # 主实例参数条
    d.rect(45, 86, 1030, 74, color=TEAL, fill_color=TEAL, fill_opacity=0.10)
    d.text(60, 110, "主实例：Gen4 x4 NVMe 0000:62:00.0（Vendor:Device = 0x1234:0x5678）", 16, "start", True,
           color=TEAL, max_width=1000)
    d.text(60, 133, "BAR0 = 0xf4000000～0xf4003fff（16 KB）　｜　MSI-X 4 向量：Vector Table = BAR0+0x2000，PBA = BAR0+0x3000",
           13.5, "start", max_width=1000)
    d.text(60, 152, "DMA：Coherent 描述符 64 B（不可缓存）　｜　Streaming 数据缓冲 4 KB（可缓存，需手动同步）",
           13.5, "start", max_width=1000)

    # 两栏标题
    d.text(45, 186, "① probe()：7 步硬件依赖链（自上而下）", 19, "start", True, color=BLUE, max_width=620)
    d.text(695, 186, "② remove()：逆序清理（自下而上）", 19, "start", True, color=PURPLE, max_width=380)
    d.line(682, 192, 682, 800, width=1, color=SLATE, dashed=True)

    steps = [
        ("1", "步骤 1　pcim_enable_device(pdev)",
         "写 0x04 Command 置 bit1 Mem=1 → BAR0 开始解码", "Command.Mem=1", AMBER),
        ("2", "步骤 2　pcim_iomap_regions(pdev, BIT(0), name)",
         "占 resource[0] 并把 0xf4000000（16 KB）映射为虚拟地址", "BAR0 → ioremap", TEAL),
        ("3", "步骤 3　pci_set_master(pdev)",
         "置 Command bit2 BusMaster=1 → 设备可发 Memory TLP", "Command.BusMaster=1", AMBER),
        ("4", "步骤 4　dma_set_mask_and_coherent(dev, DMA_BIT_MASK(64))",
         "登记 dma_mask：设备 DMA 寻址上限；失败回退 32 位", "dma_mask = 64 bit", BLUE),
        ("5", "步骤 5　pci_alloc_irq_vectors(pdev, 1, 4, MSIX|MSI|LEGACY)",
         "写 BAR0+0x2000 的 MSI-X 表 4 条；PBA 在 BAR0+0x3000", "MSI-X 4 向量", PURPLE),
        ("6", "步骤 6　dma_alloc_coherent(dev, 64, &dma, GFP_KERNEL)",
         "取不可缓存描述符区：CPU 与设备直访内存，无需同步", "Coherent 64 B", PURPLE),
        ("7", "步骤 7　writel(门铃, bar0 + DOORBELL)",
         "把描述符总线地址写进寄存器并敲门铃 → 设备开始收发", "进入工作态", GREEN),
    ]

    y0, box_h, pitch = 200, 68, 88
    for i, (num, title, action, chip, col) in enumerate(steps):
        y = y0 + i * pitch
        d.rect(45, y, 48, box_h, color=col, fill_color=col, fill_opacity=0.20)
        d.text(69, y + 44, num, 24, "middle", True, color=col)
        d.rect(93, y, 577, box_h, color=col, fill_color=col, fill_opacity=0.08)
        d.text(107, y + 27, title, 16, "start", True, max_width=550)
        d.text(107, y + 51, action, 13.5, "start", max_width=380)
        d.rect(497, y + 33, 165, 26, color=col, fill_color=col, fill_opacity=0.20)
        d.text(579, y + 51, chip, 12, "middle", True, color=col, max_width=155)
        if i < len(steps) - 1:
            d.arrow(69, y + box_h + 3, 69, y + pitch - 3, width=2, color=col, head=7)

    # remove 逆序链（自下而上）
    removes = [
        ("OK", "卸载完成：回到未使能态", "设备可被再次 probe（重新走 7 步）", "顺序铁律：与 probe 严格相反", GREEN),
        ("R4", "托管回收 BAR 与失能", "pcim_iomap_regions 自动 unmap 并释放", "pcim_enable_device 自动清 Command 位", TEAL),
        ("R3", "释放 Coherent 描述符", "dma_free_coherent(64 B, dma, cpu_addr)", "必须在硬件停机之后，否则设备写悬空地址", PURPLE),
        ("R2", "释放 IRQ 向量", "free_irq() 同步等待在途 ISR 退出", "pci_free_irq_vectors() 归还 4 个向量", BLUE),
        ("R1", "停硬件 + 禁中断（quiesce）", "写设备寄存器停 DMA，置 MSI-X Mask", "此后设备不再发 TLP、不再触发中断", AMBER),
    ]
    ry0, rbox_h, rpitch = 200, 96, 125
    for j, (tag, title, l1, l2, col) in enumerate(removes):
        y = ry0 + j * rpitch
        d.rect(695, y, 40, rbox_h, color=col, fill_color=col, fill_opacity=0.20)
        d.text(715, y + 56, tag, 16, "middle", True, color=col)
        d.rect(735, y, 340, rbox_h, color=col, fill_color=col, fill_opacity=0.08)
        d.text(749, y + 27, title, 15.5, "start", True, max_width=312)
        d.text(749, y + 51, l1, 13.5, "start", max_width=312)
        d.text(749, y + 72, l2, 13.5, "start", max_width=312)
        if j < len(removes) - 1:
            d.arrow(715, y + rpitch - 4, 715, y + rbox_h + 4, width=2, color=col, head=7)

    # 两条红线
    d.rect(45, 812, 510, 104, color=RED, fill_color=RED, fill_opacity=0.10)
    d.text(60, 838, "【症状】漏第 3 步 pci_set_master()", 15.5, "start", True, color=RED, max_width=480)
    d.text(60, 861, "Command.BusMaster 保持 0：MMIO 读写照常正常", 13.5, "start", max_width=480)
    d.text(60, 882, "设备发的 Memory 读写 TLP 被上游拒绝 → DMA 静默失败", 13.5, "start", max_width=480)
    d.text(60, 903, "判据：lspci -v 的 Control 行没有 BusMaster+", 13.5, "start", True, color=RED, max_width=480)

    d.rect(565, 812, 510, 104, color=RED, fill_color=RED, fill_opacity=0.10)
    d.text(580, 838, "【红线】devm 托管与手动释放混用", 15.5, "start", True, color=RED, max_width=480)
    d.text(580, 861, "devm_request_irq 延后到 remove 返回后才释放，而 remove 已先释放数据", 13.0, "start", max_width=490)
    d.text(580, 882, "期间中断触发 → ISR 访问已释放内存（需显式 free_irq 防 UAF）", 13.0, "start", max_width=490)
    d.text(580, 903, "后果：中断 UAF（Use-After-Free），随机崩溃", 13.5, "start", True, color=RED, max_width=480)

    d.text(560, 942, "铁律：pcim_/devm_ 只回收软件资源，不会替你复位硬件状态——所以 remove 必须按相反顺序先把硬件停干净。",
           14.5, "middle", True, max_width=1030)

    d.save("10.3-pcie-probe-lifecycle")


def dma_cache_coherence():
    d = Drawing(1120, 956, "dma-cache-coherence")

    d.text(560, 40, "非一致 SoC 上 DMA 的缓存一致性：Clean 与 Invalidate 各管一路", 26, "middle", True, max_width=1030)
    d.text(560, 70, "主实例 NVMe 0000:62:00.0：4 KB Streaming 缓冲（可缓存）＋ 64 B Coherent 描述符（不可缓存）；x86 靠硬件 snooping，不适用本图",
           16, "middle", max_width=1030)

    # 三栏对象面板
    panels = [
        (45, 300, BLUE, "CPU 核 + L1/L2 Cache", "私有副本：CPU 读写优先命中这里",
         [(SLATE, "Cache Line = 64 B（Write-Back）"), (AMBER, "Dirty = 只在 Cache，DRAM 仍是旧值")]),
        (375, 370, SLATE, "DRAM 物理内存（DMA 看到的唯一真相）", "共享真相：设备 DMA 直访这里",
         [(PURPLE, "Coherent 描述符 64 B：不可缓存，双方直访"), (BLUE, "Streaming 缓冲 4 KB：可缓存，需手动同步")]),
        (775, 300, TEAL, "NVMe 0000:62:00.0（Gen4 x4）", "BAR0 = 0xf4000000～0xf4003fff",
         [(TEAL, "DMA 引擎：Memory Read / Write TLP"), (PURPLE, "MSI-X 表 BAR0+0x2000，PBA +0x3000")]),
    ]
    for px, pw, pcol, ptitle, psub, inners in panels:
        d.rect(px, 92, pw, 158, color=pcol, fill_color=pcol, fill_opacity=0.08)
        d.text(px + 14, 118, ptitle, 16, "start", True, color=pcol, max_width=pw - 24)
        d.text(px + 14, 138, psub, 12.5, "start", max_width=pw - 24)
        for k, (icol, itxt) in enumerate(inners):
            iy = 148 + k * 48
            d.rect(px + 12, iy, pw - 24, 40, color=icol, fill_color=icol, fill_opacity=0.13)
            d.text(px + pw / 2, iy + 25, itxt, 12.5, "middle", True, color=icol, max_width=pw - 36)

    # ---------------- 上路：DMA_TO_DEVICE ----------------
    d.rect(30, 266, 1060, 298, color=BLUE, width=2, dashed=True)
    d.text(50, 292, "上路 · DMA_TO_DEVICE（发送）：CPU 备好数据 → 设备从 DRAM 读走", 18, "start", True,
           color=BLUE, max_width=780)
    d.text(1075, 292, "数据流：CPU → DRAM → 设备", 13.5, "end", True, color=AMBER, max_width=240)
    d.text(50, 314, "内核 API：dma_map_single(&pdev->dev, buf, 4096, DMA_TO_DEVICE) —— map 时按方向执行 Clean，把 Dirty 行刷回 DRAM",
           13.5, "start", max_width=1030)

    send_cells = [
        (45, 300, BLUE, "① CPU 侧：写缓冲 + Clean",
         ["CPU 写 4 KB 到缓冲区，命中 Cache",
          "Cache Line = Dirty（DRAM 仍是旧值）",
          "② dma_map_single(…, DMA_TO_DEVICE)",
          "Clean：Dirty 行刷回 DRAM → Clean"],
         AMBER, "所有权：CPU 拥有 → 借给设备"),
        (375, 370, SLATE, "DRAM 物理内存（4 KB Streaming 缓冲）",
         ["Clean 之前：DRAM 里还是旧数据",
          "Clean 之后：DRAM = 新数据，与 Cache 一致",
          "64 B 描述符在 Coherent 区：始终一致",
          "设备 DMA 只认 DRAM 这一份"],
         SLATE, "设备视角：总线地址（物理地址或 IOVA）"),
        (775, 300, TEAL, "③④ 设备侧：门铃 + DMA 读",
         ["③ CPU 写 BAR0 门铃（MMIO）启动 DMA",
          "④ DMA 引擎发 Memory Read TLP",
          "从 DRAM 读走 4 KB 新数据",
          "（设备看不到 CPU 的 Cache）"],
         AMBER, "所有权：设备借用期间 CPU 禁止读写"),
    ]
    for cx, cw, ccol, ctitle, lines, tcol, tag in send_cells:
        d.rect(cx, 328, cw, 170, color=ccol, fill_color=ccol, fill_opacity=0.10)
        d.text(cx + 14, 352, ctitle, 15, "start", True, color=ccol, max_width=cw - 28)
        for k, line in enumerate(lines):
            d.text(cx + 14, 376 + k * 20, line, 13, "start", max_width=cw - 28)
        d.rect(cx + 12, 452, cw - 24, 30, color=tcol, fill_color=tcol, fill_opacity=0.16)
        d.text(cx + cw / 2, 472, tag, 12, "middle", True, color=tcol, max_width=cw - 36)

    d.arrow(347, 413, 373, 413, width=3, color=AMBER, head=9)
    d.arrow(747, 413, 773, 413, width=3, color=AMBER, head=9)

    d.rect(45, 508, 1030, 46, color=RED, fill_color=RED, fill_opacity=0.10)
    d.text(560, 537, "【漏 Clean】没调 dma_map_single 或方向写错 → DRAM 停在旧数据 → NVMe 从 DRAM 读走旧数据：发送内容错乱且不报错",
           13.5, "middle", True, color=RED, max_width=1000)

    # ---------------- 下路：DMA_FROM_DEVICE ----------------
    d.rect(30, 580, 1060, 298, color=TEAL, width=2, dashed=True)
    d.text(50, 606, "下路 · DMA_FROM_DEVICE（接收）：设备写 DRAM → CPU 读回前先 Invalidate", 18, "start", True,
           color=TEAL, max_width=780)
    d.text(1075, 606, "数据流：设备 → DRAM → CPU", 13.5, "end", True, color=AMBER, max_width=240)
    d.text(50, 628, "内核 API：dma_sync_single_for_cpu(&pdev->dev, dma, 4096, DMA_FROM_DEVICE) —— 按方向执行 Invalidate，作废 Cache 旧副本",
           13.5, "start", max_width=1030)

    recv_cells = [
        (45, 300, BLUE, "③④ CPU 侧：Invalidate + 读",
         ["③ dma_sync_single_for_cpu(…, ",
          "DMA_FROM_DEVICE) → Invalidate",
          "作废 Cache 旧行，读穿透到 DRAM",
          "④ CPU 读到 4 KB 新数据"],
         AMBER, "所有权：设备交回 → CPU 重新拥有"),
        (375, 370, SLATE, "DRAM 物理内存（4 KB Streaming 缓冲）",
         ["设备写入后：DRAM = 新数据",
          "但 CPU 的 Cache 里还留着旧副本",
          "两份数据不一致 → 必须软件介入",
          "64 B 描述符在 Coherent 区：不受影响"],
         SLATE, "设备视角：总线地址（物理地址或 IOVA）"),
        (775, 300, TEAL, "①② 设备侧：DMA 写 + MSI-X",
         ["① DMA 引擎发 Memory Write TLP",
          "把 4 KB 新数据写进 DRAM",
          "② 发 MSI-X：写 BAR0+0x2000 表项",
          "指向的地址（Posted Write）通知 CPU"],
         AMBER, "所有权：设备写完 → 交回 CPU"),
    ]
    for cx, cw, ccol, ctitle, lines, tcol, tag in recv_cells:
        d.rect(cx, 642, cw, 170, color=ccol, fill_color=ccol, fill_opacity=0.10)
        d.text(cx + 14, 666, ctitle, 15, "start", True, color=ccol, max_width=cw - 28)
        for k, line in enumerate(lines):
            d.text(cx + 14, 690 + k * 20, line, 13, "start", max_width=cw - 28)
        d.rect(cx + 12, 766, cw - 24, 30, color=tcol, fill_color=tcol, fill_opacity=0.16)
        d.text(cx + cw / 2, 786, tag, 12, "middle", True, color=tcol, max_width=cw - 36)

    d.arrow(773, 727, 747, 727, width=3, color=AMBER, head=9)
    d.arrow(373, 727, 347, 727, width=3, color=AMBER, head=9)

    d.rect(45, 822, 1030, 46, color=RED, fill_color=RED, fill_opacity=0.10)
    d.text(560, 851, "【漏 Invalidate】少调 dma_sync_single_for_cpu → CPU 命中 Cache 里的旧副本，读到旧数据：偶发、与负载相关、最难查",
           13.5, "middle", True, color=RED, max_width=1000)

    d.text(560, 910, "只有 DRAM 是 CPU 与设备共享的唯一一份；Cache 是 CPU 私有副本——何时对齐，完全由驱动调用的 DMA API 与方向参数决定。",
           15, "middle", True, max_width=1030)
    d.text(560, 936, "红线：map 与 unmap 之间缓冲区归设备所有，CPU 不得读写；Coherent 区无需同步，Streaming 区每次传输前后都必须同步。",
           14, "middle", color=RED, max_width=1030)

    d.save("10.3-pcie-dma-cache-coherence")


if __name__ == "__main__":
    probe_lifecycle()
    dma_cache_coherence()
    if OVERFLOW:
        print("[WARN] 文字超出给定宽度：")
        for name, value, got, limit in OVERFLOW:
            print(f"  {name}: {got} > {limit} :: {value}")
    else:
        print("[OK] 全部文字均在给定宽度内")
    print(f"[OK] SVG 输出目录：{SVG_DIR}")
    print(f"[OK] PNG 预览目录：{PREVIEW_DIR}")
