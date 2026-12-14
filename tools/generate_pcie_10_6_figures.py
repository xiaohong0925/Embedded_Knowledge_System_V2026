# -*- coding: utf-8 -*-
"""生成 B-D.10.6 的两张 6 色语义 SVG 与 PNG 预览。

用法：
    "C:/Users/75672/AppData/Local/Python/pythoncore-3.14-64/python.exe" tools/generate_pcie_10_6_figures.py

产物：
    docs/B. 总线协议/D. 专用网络总线/images/10.6-pcie-ep-card-arch.svg
    docs/B. 总线协议/D. 专用网络总线/images/10.6-pcie-dma-ring-sequence.svg
    reviews/evidence/B-D.10/10.6-pcie-ep-card-arch-preview.png
    reviews/evidence/B-D.10/10.6-pcie-dma-ring-sequence-preview.png

图内字符红线：只用 → ↓ 【红线】 【对照】 【分水岭】 等 Windows msyh 安全字符，
禁止 ✓ ✕ ↔ ⚠ 等易缺字符号。
"""

from __future__ import annotations

import math
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SVG_DIR = ROOT / "docs/B. 总线协议/D. 专用网络总线/images"
PREVIEW_DIR = ROOT / "reviews/evidence/B-D.10"
SVG_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

# 6 色语义色板（agent.md §12.8）
BLUE = "#2563eb"    # 主机侧 / CPU / 通路 1 下行 MMIO 控制面
TEAL = "#0d9488"    # Endpoint / BAR0 寄存器窗口 / EP 硬件
AMBER = "#d97706"   # 对照提示 / 中间拦截 / QEMU edu 后备路径
PURPLE = "#7c3aed"  # 内核资源对象（一致性描述符环）/ 通路 3 上行 MSI-X
GREEN = "#15803d"   # 通路 2 上行 DMA 数据面 / 闭环成功
RED = "#b91c1c"     # 硬红线 / 分水岭 / 拦截失败
SLATE = "#475569"   # 公共基座 / 注释 / 空闲态

FORBIDDEN = ("✓", "✕", "✖", "↔", "⚠")

FONT_FILES = [
    (False, "C:/Windows/Fonts/msyh.ttc"),
    (True, "C:/Windows/Fonts/msyhbd.ttc"),
    (False, "C:/Windows/Fonts/simhei.ttf"),
    (False, "C:/Windows/Fonts/simsun.ttc"),
]


def load_font(size: float, bold: bool = False):
    for is_bold, name in FONT_FILES:
        if is_bold != bold:
            continue
        if Path(name).exists():
            return ImageFont.truetype(name, int(round(size)))
    for _, name in FONT_FILES:
        if Path(name).exists():
            return ImageFont.truetype(name, int(round(size)))
    return ImageFont.load_default()


def _tint(hex_color: str, ratio: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return "#%02x%02x%02x" % (
        int(255 * (1 - ratio) + r * ratio),
        int(255 * (1 - ratio) + g * ratio),
        int(255 * (1 - ratio) + b * ratio),
    )


class Drawing:
    """同时产出 SVG 与 Pillow 预览的绘图对象（沿用 10.1~10.5 生成脚本的做法）。"""

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.parts: list[str] = []
        self.warnings: list[str] = []
        self.image = Image.new("RGB", (width, height), "white")
        self.draw = ImageDraw.Draw(self.image)
        self._fonts: dict[tuple[float, bool], object] = {}

    # ---- 基础图元 -------------------------------------------------------
    def font(self, size: float, bold: bool = False):
        key = (round(float(size), 1), bold)
        if key not in self._fonts:
            self._fonts[key] = load_font(size, bold)
        return self._fonts[key]

    def measure(self, value: str, size: float, bold: bool = False) -> float:
        return self.font(size, bold).getlength(value)

    def rect(self, x, y, w, h, color=None, fill=None, opacity=0.12, width=2,
             dashed=False, rx=6):
        if x < 0 or y < 0 or x + w > self.width or y + h > self.height:
            self.warnings.append(f"rect 越界 ({x},{y},{w},{h})")
        stroke = color or "currentColor"
        dash = ' stroke-dasharray="7 5"' if dashed else ""
        if fill:
            fill_attr = f'fill="{fill}" fill-opacity="{opacity}"'
            pil_fill = _tint(fill, opacity)
        else:
            fill_attr = 'fill="none"'
            pil_fill = "white"
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" {fill_attr} '
            f'stroke="{stroke}" stroke-width="{width}"{dash}/>'
        )
        self.draw.rounded_rectangle(
            (x, y, x + w, y + h), radius=int(min(rx, w / 2, h / 2)),
            fill=pil_fill, outline=color or "#263746",
            width=int(max(1, round(width))),
        )

    def line(self, x1, y1, x2, y2, width=2, color=None, dashed=False):
        stroke = color or "currentColor"
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        self.parts.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" '
            f'stroke-width="{width}"{dash}/>'
        )
        pil_color = color or "#263746"
        pil_width = int(max(1, round(width)))
        if dashed:
            total = math.hypot(x2 - x1, y2 - y1)
            if total <= 0:
                return
            step = 11.0
            n = max(1, int(total / step))
            for i in range(n + 1):
                t0 = min(1.0, i * step / total)
                t1 = min(1.0, (i * step + 6.0) / total)
                if t1 <= t0:
                    continue
                self.draw.line(
                    (x1 + (x2 - x1) * t0, y1 + (y2 - y1) * t0,
                     x1 + (x2 - x1) * t1, y1 + (y2 - y1) * t1),
                    fill=pil_color, width=pil_width,
                )
        else:
            self.draw.line((x1, y1, x2, y2), fill=pil_color, width=pil_width)

    def _head(self, x2, y2, ang, color, head):
        p1 = (x2, y2)
        p2 = (x2 - head * math.cos(ang - 0.45), y2 - head * math.sin(ang - 0.45))
        p3 = (x2 - head * math.cos(ang + 0.45), y2 - head * math.sin(ang + 0.45))
        pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in (p1, p2, p3))
        self.parts.append(f'<polygon points="{pts}" fill="{color}"/>')
        self.draw.polygon([p1, p2, p3], fill=color)

    def arrow(self, x1, y1, x2, y2, color, width=3, head=13, dashed=False):
        ang = math.atan2(y2 - y1, x2 - x1)
        ex = x2 - head * 0.55 * math.cos(ang)
        ey = y2 - head * 0.55 * math.sin(ang)
        self.line(x1, y1, ex, ey, width=width, color=color, dashed=dashed)
        self._head(x2, y2, ang, color, head)

    def poly_arrow(self, pts, color, width=3, head=13, dashed=False):
        """折线箭头：pts 为 [(x, y), ...]，箭头落在最后一个点上。"""
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if i == len(pts) - 2:
                ang = math.atan2(y2 - y1, x2 - x1)
                ex = x2 - head * 0.55 * math.cos(ang)
                ey = y2 - head * 0.55 * math.sin(ang)
                self.line(x1, y1, ex, ey, width=width, color=color, dashed=dashed)
                self._head(x2, y2, ang, color, head)
            else:
                self.line(x1, y1, x2, y2, width=width, color=color, dashed=dashed)

    def text(self, x, y, value, size=16, anchor="start", bold=False, color=None,
             maxw=None):
        if maxw is not None:
            got = self.measure(value, size, bold)
            if got > maxw:
                self.warnings.append(
                    f"文字超宽 {got:.0f}px > {maxw}px @({x},{y})：{value[:44]}"
                )
        if y > self.height or x > self.width:
            self.warnings.append(f"文字越界 ({x},{y})：{value[:30]}")
        fill = color or "currentColor"
        self.parts.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" '
            f'font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(value)}</text>'
        )
        pil_anchor = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
        self.draw.text((x, y), value, font=self.font(size, bold),
                       fill=color or "#172733", anchor=pil_anchor)

    def legend(self, x, y, items, size=14, gap=34):
        """items: [(color, label)]，横向排布的小色块图例。"""
        cur = x
        for color, label in items:
            self.rect(cur, y - 13, 16, 16, color=color, fill=color, opacity=0.30,
                      width=1.5, rx=3)
            self.text(cur + 23, y, label, size, "start")
            cur += 23 + self.measure(label, size) + gap
        return cur

    # ---- 落盘 -----------------------------------------------------------
    def save(self, stem: str, title: str):
        source = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
            f'role="img" style="max-width:{self.width}px;width:100%">\n'
            f'<title>{escape(title)}</title>\n' + "\n".join(self.parts) + "\n</svg>\n"
        )
        for ch in FORBIDDEN:
            if ch in source:
                self.warnings.append(f"出现 Windows 易缺字符号 {ch!r}")
        svg_path = SVG_DIR / f"{stem}.svg"
        png_path = PREVIEW_DIR / f"{stem}-preview.png"
        svg_path.write_text(source, encoding="utf-8")
        self.image.save(png_path)
        print(f"[OK] {svg_path.relative_to(ROOT)}")
        print(f"[OK] {png_path.relative_to(ROOT)}")
        for w in self.warnings:
            print(f"[WARN] {stem}: {w}")
        return not self.warnings


# ---------------------------------------------------------------------------
# 图 1：EP 卡内部结构 + BAR0 寄存器窗口 + 三条通路
# ---------------------------------------------------------------------------
def ep_card_arch() -> bool:
    d = Drawing(1400, 1010)
    d.text(700, 42, "FPGA PCIe EP 卡内部结构、BAR0 寄存器窗口与三条通路",
           25, "middle", True, maxw=1340)
    d.text(700, 74, "统一实例：0000:01:00.0（FPGA PCIe EP 卡，Gen3/4 x4）；"
                     "BAR0 64 KB 寄存器窗口映射在 CPU 物理地址 0xf4000000",
           15.5, "middle", maxw=1340)
    d.legend(25, 102, [
        (BLUE, "主机侧 CPU / 驱动"),
        (TEAL, "FPGA EP 卡侧"),
        (GREEN, "通路 2 上行 DMA"),
        (PURPLE, "通路 3 上行 MSI-X"),
        (RED, "红线 / 分水岭"),
        (SLATE, "公共基座"),
    ], size=13.5, gap=26)

    # ---- 两个分区 ----
    d.rect(25, 118, 445, 634, color=BLUE, fill=BLUE, opacity=0.05, dashed=True, width=1.5)
    d.text(45, 142, "主机侧：CPU / 内核驱动 / 主存 / Root Complex",
           15, "start", True, color=BLUE, maxw=405)
    d.rect(930, 118, 445, 634, color=TEAL, fill=TEAL, opacity=0.05, dashed=True, width=1.5)
    d.text(950, 142, "FPGA EP 卡侧（0000:01:00.0）", 15, "start", True, color=TEAL, maxw=405)

    # ---- 左：主机侧四块 ----
    d.rect(45, 158, 405, 128, color=BLUE, fill=BLUE, opacity=0.12)
    d.text(61, 184, "CPU / 内核驱动 ep_card", 15, "start", True, color=BLUE, maxw=373)
    d.text(61, 208, "MMIO 控制面：readl/writel(card->bar0 + REG_x)", 12.5, "start", maxw=373)
    d.text(61, 230, "probe 首读 ID 探活；pci_set_master() 打开 BusMaster+", 12.5, "start", maxw=373)
    d.text(61, 252, "ep_irq_handler()：读挂起位 → 写 1 清除 → complete()", 12.5, "start", maxw=373)
    d.text(61, 274, "wait_for_completion_timeout() 等中断，超时走停机清理", 12.5, "start", maxw=373)

    d.rect(45, 304, 405, 220, color=PURPLE, fill=PURPLE, opacity=0.10)
    d.text(61, 330, "主机内存 DRAM（两块分工）", 15, "start", True, color=PURPLE, maxw=373)
    d.rect(60, 344, 375, 80, color=PURPLE, fill=PURPLE, opacity=0.14, width=1.5)
    d.text(74, 368, "Coherent 描述符环 ring_dma", 13.5, "start", True, maxw=347)
    d.text(74, 390, "dma_alloc_coherent(64 × ep_desc) = 64 × 16 B = 1 KB", 12.5, "start", maxw=347)
    d.text(74, 412, "双方长期共享：CPU 写、EP 读，不需要 Cache 同步", 12.5, "start", maxw=347)
    d.rect(60, 434, 375, 80, color=BLUE, fill=BLUE, opacity=0.12, width=1.5)
    d.text(74, 458, "Streaming 数据缓冲 data_dma", 13.5, "start", True, maxw=347)
    d.text(74, 480, "dma_map_single(buf, 4096, DMA_TO_DEVICE)", 12.5, "start", maxw=347)
    d.text(74, 502, "单次搬运：map 时 Cache Clean，unmap 交还所有权", 12.5, "start", maxw=347)

    d.rect(45, 542, 405, 100, color=SLATE, fill=SLATE, opacity=0.12)
    d.text(61, 568, "Root Complex / Root Port", 15, "start", True, color=SLATE, maxw=373)
    d.text(61, 592, "PCIe Gen3/4 x4 链路：TLP 转发与地址翻译", 12.5, "start", maxw=373)
    d.text(61, 616, "配置空间 Command：Mem+ 与 BusMaster+ 由驱动置位", 12.5, "start", maxw=373)

    d.rect(45, 660, 405, 80, color=SLATE, fill=SLATE, opacity=0.06, dashed=True, width=1.5)
    d.text(61, 684, "用户态探针（只做控制面）", 14, "start", True, color=SLATE, maxw=373)
    d.text(61, 706, "devmem 0xf4000000 / sysfs resource0 mmap / UIO", 12.5, "start", maxw=373)
    d.text(61, 728, "DMA 数据面必须回内核态（Cache 与 IOMMU 做不对）", 12.5, "start", maxw=373)

    # ---- 右：EP 卡侧四块 ----
    d.rect(950, 158, 405, 63, color=TEAL, fill=TEAL, opacity=0.16)
    d.text(966, 184, "PCIe EP 硬核（SerDes + TLP 引擎）", 15, "start", True, color=TEAL, maxw=373)
    d.text(966, 208, "收 MWr/MRd → 写 BAR0 或回 Completion；上行发 MRd/MWr",
           12.5, "start", maxw=373)

    d.rect(950, 236, 405, 270, color=TEAL, fill=TEAL, opacity=0.10)
    d.text(966, 262, "BAR0 寄存器窗口（64 KB，CPU 地址 0xf4000000）",
           14, "start", True, color=TEAL, maxw=373)
    d.text(966, 284, "pcim_iomap_regions(pdev, BIT(0), \"ep_card\") → card->bar0",
           12, "start", maxw=373)
    d.line(962, 296, 1343, 296, 1, color=TEAL)
    regs = [
        ("0x00 ID", "0xCAED0001 只读魔数（探活第一读）"),
        ("0x08 CTRL", "Bit0 使能 / Bit1 门铃 / Bit2 中止"),
        ("0x0C STATUS", "Bit0 DMA 忙 / Bit1 完成（W1C）"),
        ("0x10 IRQ_STATUS", "中断挂起位（W1C），0x14 使能"),
        ("0x20/0x24 DESC_LO/HI", "环总线地址，0x28 DESC_NUM"),
    ]
    for i, (key, val) in enumerate(regs):
        y = 320 + i * 26
        d.text(966, y, key, 12.5, "start", True, maxw=150)
        d.text(1343, y, val, 12.5, "end", maxw=230)
    d.text(966, 456, "门铃 = 写 CTRL 触发硬件边沿逻辑；W1C = 写 1 清除",
           12, "start", color=SLATE, maxw=373)
    d.text(966, 478, "描述符 {addr_lo, addr_hi, len, flags} 与 FPGA 约定小端",
           12, "start", color=SLATE, maxw=373)

    d.rect(950, 521, 405, 90, color=PURPLE, fill=PURPLE, opacity=0.10)
    d.text(966, 547, "MSI-X 发生器（2 向量）", 15, "start", True, color=PURPLE, maxw=373)
    d.text(966, 571, "向量 0 = DMA 完成 → ep_irq_handler()；向量 1 = 错误上报",
           12.5, "start", maxw=373)
    d.text(966, 593, "搬运完成发 4 B Posted Write TLP 到 MSI-X 表项地址",
           12.5, "start", maxw=373)

    d.rect(950, 626, 405, 114, color=GREEN, fill=GREEN, opacity=0.10)
    d.text(966, 652, "DMA 引擎 + 卡内 DDR 缓冲", 15, "start", True, color=GREEN, maxw=373)
    d.text(966, 676, "凭 BusMaster+ 主动发 MRd/MWr TLP：读 ring[0] → 搬 4 KB",
           12.5, "start", maxw=373)
    d.text(966, 698, "描述符格式与位序约定见寄存器手册，逐字节对齐",
           12.5, "start", maxw=373)
    d.text(966, 720, "漏 pci_set_master() → TLP 被 RC 拦截，DMA 永远不动",
           12.5, "start", color=RED, maxw=373)

    # ---- 三条通路（不交叉：1 → 3 → 2 自上而下） ----
    d.arrow(455, 250, 945, 250, BLUE, width=3, head=13)
    d.text(700, 206, "通路 1（蓝）· 下行 MMIO 控制面", 14, "middle", True,
           color=BLUE, maxw=420)
    d.text(700, 228, "CPU → RC → BAR0：写 DESC_LO/HI/NUM，再按 CTRL 门铃",
           12.5, "middle", maxw=440)

    d.poly_arrow([(945, 566), (900, 566), (900, 276), (455, 276)], PURPLE,
                 width=3, head=13)
    d.text(672, 304, "通路 3（紫）· 上行 MSI-X 中断面", 14, "middle", True,
           color=PURPLE, maxw=400)
    d.text(672, 326, "搬运完成 → 4 B Posted Write TLP → 唤醒 ep_irq_handler()",
           12.5, "middle", maxw=420)

    d.poly_arrow([(945, 680), (860, 680), (860, 430), (455, 430)], GREEN,
                 width=3, head=13)
    d.text(650, 458, "通路 2（绿）· 上行 DMA 数据面", 14, "middle", True,
           color=GREEN, maxw=380)
    d.text(650, 480, "EP 凭 BusMaster+ 主动发 MRd/MWr TLP：读环、搬 4 KB 数据",
           12.5, "middle", maxw=380)

    # ---- 底部对比条 ----
    d.rect(25, 772, 670, 112, color=RED, fill=RED, opacity=0.10)
    d.text(45, 800, "【分水岭】ID 探活：readl(bar0 + 0x00) == 0xCAED0001",
           15, "start", True, color=RED, maxw=630)
    d.text(45, 826, "读对 → 枚举 / BAR 分配 / 地址翻译 / 映射四层全通，问题进入接口层",
           12.5, "start", maxw=630)
    d.text(45, 850, "读回全 1（0xFFFFFFFF）→ 地址翻译（设备树 ranges / ATU，10.2）",
           12.5, "start", maxw=630)
    d.text(45, 872, "读回全 0 → BAR 没分到地址；读回乱码 → 信号质量（10.4）",
           12.5, "start", maxw=630)

    d.rect(705, 772, 670, 112, color=AMBER, fill=AMBER, opacity=0.10)
    d.text(725, 800, "【对照】QEMU edu（1234:11e8）后备路径", 15, "start", True,
           color=AMBER, maxw=630)
    d.text(725, 826, "0x00 = 0x010000ed、0x04 写后按位取反、0x80..0x98 单次 DMA 寄存器",
           12.5, "start", maxw=630)
    d.text(725, 850, "卡内 4 KB 缓冲在 BAR0 偏移 0x40000；只有单次搬移，没有描述符环",
           12.5, "start", maxw=630)
    d.text(725, 872, "DMA mask 只有 28 位：先在虚拟环境把 map / 中断 / 门铃手感练出来",
           12.5, "start", maxw=630)

    d.text(700, 916, "读法：左列自上而下是主机侧四块（CPU / 主存 / RC / 探针），"
                      "右列是 EP 卡侧四块（硬核 / BAR0 / MSI-X / DMA 引擎）。",
           12.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 940, "中间三条箭头自上而下按 1（蓝，下行控制）→ 3（紫，上行中断）→ 2（绿，上行数据）排布，"
                      "箭头指向就是 TLP 的发起方向。",
           12.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 964, "证据边界：寄存器偏移、魔数与描述符格式取自本节教学实例（通行结构，不绑定厂商）；"
                      "QEMU edu 的寄存器与 28 位 mask 取自 QEMU hw/misc/edu.c。",
           12.5, "middle", color=SLATE, maxw=1340)
    return d.save("10.6-pcie-ep-card-arch", "FPGA PCIe EP 卡内部结构与三条通路")


# ---------------------------------------------------------------------------
# 图 2：6 步软硬件协作时间线 + 超时/卸载清理红线
# ---------------------------------------------------------------------------
def dma_ring_sequence() -> bool:
    d = Drawing(1400, 1190)
    d.text(700, 42, "一次 DMA 搬运的 6 步软硬件协作时间线与超时 / 卸载清理红线",
           25, "middle", True, maxw=1340)
    d.text(700, 74, "统一实例：0000:01:00.0 主机 → 卡方向 4 KB 搬运（DMA_TO_DEVICE）；"
                     "描述符环 ring_dma 用一致性 DMA，数据缓冲 data_dma 用流式 DMA",
           15, "middle", maxw=1340)

    lanes = [
        (BLUE, 215, 380, "驱动 CPU 侧", "ep_dma_send() / ep_irq_handler()"),
        (PURPLE, 610, 380, "主机 DRAM 内存", "ring_dma（Coherent）/ data_dma（Streaming）"),
        (TEAL, 1005, 370, "FPGA EP 硬件", "BAR0 寄存器 / DMA 引擎 / MSI-X"),
    ]
    d.rect(25, 100, 180, 52, color=SLATE, fill=SLATE, opacity=0.08, width=1.5)
    d.text(115, 124, "时间顺序", 14, "middle", True, color=SLATE, maxw=160)
    d.text(115, 144, "自上而下 ↓", 12, "middle", color=SLATE, maxw=160)
    for color, x, w, title, sub in lanes:
        d.rect(x, 100, w, 52, color=color, fill=color, opacity=0.16)
        d.text(x + 14, 124, title, 14.5, "start", True, color=color, maxw=w - 28)
        d.text(x + 14, 144, sub, 12, "start", maxw=w - 28)

    steps = [
        {
            "no": 1, "accent": BLUE, "title": ("映射数据缓冲", "Cache Clean 移交所有权"),
            "cells": [
                ("on", ["dma_map_single(dev, buf, 4096, DMA_TO_DEVICE)",
                        "Cache Clean：把 CPU 写过的 Cache Line 刷回内存",
                        "拿到总线地址 data_dma，数据所有权交给设备"]),
                ("note", ["data_dma 指向的 4 KB 缓冲",
                          "此刻归设备所有：CPU 不再直接改写"]),
                ("idle", ["（空闲：等门铃）"]),
            ],
        },
        {
            "no": 2, "accent": BLUE, "title": ("填描述符 + 写屏障", "小端 cpu_to_le32"),
            "cells": [
                ("on", ["写 Coherent 描述符 ring[0]（cpu_to_le32 小端）",
                        "dma_wmb()：确保描述符先对设备可见",
                        "此刻还没碰 MMIO 寄存器"]),
                ("on", ["ring[0] = {addr_lo, addr_hi, len=4096, flags=VALID}",
                        "一致性内存：CPU 写完 EP 直接可见，无需同步",
                        "环长期共享，数据缓冲只归本次搬运"]),
                ("idle", ["（尚未收到任务）"]),
            ],
        },
        {
            "no": 3, "accent": BLUE, "title": ("写环基址 + 按门铃", "Posted Write 触发边沿"),
            "cells": [
                ("on", ["writel() 写 DESC_LO/HI 环基址与 DESC_NUM",
                        "再写 CTRL_ENABLE | CTRL_DMA_START 门铃",
                        "Posted Write：写完即返回，CPU 进入休眠"]),
                ("idle", ["（内容不变）"]),
                ("note", ["BAR0 看到 CTRL 位翻转 → 门铃边沿触发",
                          "DMA 引擎开始取描述符"]),
            ],
        },
        {
            "no": 4, "accent": TEAL, "title": ("EP 读环并搬运 4 KB", "上行 MRd TLP"),
            "cells": [
                ("note", ["wait_for_completion_timeout() 睡眠等待"]),
                ("on", ["被 EP 读：先 ring[0] 描述符，再 4 KB 数据",
                        "搬运期间 CPU 不可触碰 data_dma"]),
                ("on", ["DMA 引擎发 MRd TLP 读 ring[0]",
                        "再向 data_dma 发 MRd TLP 搬运 4 KB",
                        "数据落到卡内 DDR 缓冲"]),
            ],
        },
        {
            "no": 5, "accent": TEAL, "title": ("MSI-X 中断 + W1C", "读挂起位 → 写 1 清除"),
            "cells": [
                ("on", ["ep_irq_handler()：readl(IRQ_STATUS) 读挂起位",
                        "写 1 清除（W1C）→ complete(&dma_done)"]),
                ("note", ["（数据已在卡内，主机缓冲可回收）"]),
                ("on", ["搬运完成：置位 STATUS 完成位与 IRQ_STATUS",
                        "MSI-X 向量 0 → 发 4 B Posted Write TLP"]),
            ],
        },
        {
            "no": 6, "accent": GREEN, "title": ("等完成 + 解映射", "回收内存所有权"),
            "cells": [
                ("on", ["wait_for_completion_timeout() 返回",
                        "dma_unmap_single() 回收所有权"]),
                ("note", ["缓冲回到 CPU 手里：可再次填充或释放",
                          "反向（DMA_FROM_DEVICE）：unmap 内含 Cache Invalidate"]),
                ("idle", ["（空闲：STATUS 的 DMA 忙位已清）"]),
            ],
        },
    ]

    y0, rh, gap = 165, 100, 15
    for i, st in enumerate(steps):
        y = y0 + i * (rh + gap)
        accent = st["accent"]
        d.rect(25, y, 1350, rh, color=SLATE, fill=SLATE, opacity=0.04, width=1)
        d.rect(35, y + 12, 70, 28, color=accent, fill=accent, opacity=0.20,
               width=1.5, rx=5)
        d.text(70, y + 31, "步骤 " + str(st["no"]), 13, "middle", True,
               color=accent, maxw=62)
        d.text(35, y + 62, st["title"][0], 13, "start", True, maxw=165)
        d.text(35, y + 82, st["title"][1], 12, "start", color=SLATE, maxw=165)
        if i < len(steps) - 1:
            d.arrow(70, y + 92, 70, y + rh + gap + 8, SLATE, width=2, head=8)

        for k, (state, lines) in enumerate(st["cells"]):
            color, lx, lw, _, _ = lanes[k]
            cy, ch = y + 8, rh - 16
            if state == "on":
                d.rect(lx, cy, lw, ch, color=color, fill=color, opacity=0.12, width=2)
                for j, line in enumerate(lines):
                    d.text(lx + 12, cy + 32 + j * 22, line, 12.5, "start", maxw=lw - 24)
            elif state == "note":
                d.rect(lx, cy, lw, ch, color=SLATE, fill=SLATE, opacity=0.03,
                       dashed=True, width=1.2)
                for j, line in enumerate(lines):
                    d.text(lx + 12, cy + 32 + j * 22, line, 12, "start",
                           color=SLATE, maxw=lw - 24)
            else:
                d.rect(lx, cy, lw, ch, color=SLATE, fill=SLATE, opacity=0.03,
                       dashed=True, width=1.2)
                d.text(lx + lw / 2, cy + ch / 2 + 4, lines[0], 12, "middle",
                       color=SLATE, maxw=lw - 24)

    # ---- 红线区 ----
    d.rect(25, 862, 1350, 232, color=RED, fill=RED, opacity=0.08)
    d.text(45, 894, "【红线】超时与卸载清理：硬件还在搬运时，严禁直接 dma_unmap_single()",
           17, "start", True, color=RED, maxw=1310)

    d.rect(45, 910, 650, 168, color=RED, fill=RED, opacity=0.10, width=1.5)
    d.text(61, 936, "超时路径（wait_for_completion_timeout 返回 0）",
           14, "start", True, color=RED, maxw=618)
    for j, line in enumerate([
        "① 写 CTRL_DMA_ABORT（bit2）：命令硬件中止搬运",
        "② readl(REG_STATUS) 冲刷 Posted Write：确认中止写已到设备",
        "③ 轮询 STATUS.DMA_BUSY：确认硬件退出忙态",
        "④ synchronize_irq()：等在途的中断处理函数跑完",
        "⑤ 最后才 dma_unmap_single()（卡死在 BUSY 时宁可不解映射）",
    ]):
        d.text(61, 962 + j * 22, line, 12.5, "start", maxw=618)

    d.rect(715, 910, 640, 168, color=AMBER, fill=AMBER, opacity=0.10, width=1.5)
    d.text(731, 936, "probe() 失败与 remove()：谁托管、谁要自己释放",
           14, "start", True, color=AMBER, maxw=608)
    for j, line in enumerate([
        "pcim_enable_device() 托管 BAR 映射与 pci_alloc_irq_vectors()",
        "但 dma_alloc_coherent() 不受托管：必须手动 dma_free_coherent()",
        "中断用非托管 request_irq()：devm 释放晚于 remove()，会开 UAF 窗口",
        "顺序：停硬件 + readl() 冲刷 → free_irq() → 释向量 → dma_free_coherent()",
        "漏掉 dma_free_coherent() = 每次 probe 失败泄漏 1 KB 一致性内存",
    ]):
        d.text(731, 962 + j * 22, line, 12.5, "start", maxw=608)

    d.text(700, 1124, "读法：三列泳道分别是驱动 CPU 侧、主机 DRAM、FPGA EP 硬件；"
                      "每行是一个步骤，彩色实框是这一步的动作主体，虚线框是同一步里另外两方的状态。",
           12.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 1148, "证据边界：步骤与寄存器位定义取自本节教学实例（通行结构，不绑定厂商）；"
                      "超时与卸载清理顺序是 DMA API 的通用约束（Documentation/core-api/dma-api.rst）。",
           12.5, "middle", color=SLATE, maxw=1340)
    return d.save("10.6-pcie-dma-ring-sequence", "一次 DMA 搬运的 6 步时间线与清理红线")


if __name__ == "__main__":
    results = [ep_card_arch(), dma_ring_sequence()]
    if all(results):
        print("[OK] 两张 SVG 与两张 PNG 预览全部生成，无排版告警。")
    else:
        print("[FAIL] 存在排版告警，请按上面的 [WARN] 修正。")
