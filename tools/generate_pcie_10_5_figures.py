# -*- coding: utf-8 -*-
"""生成 B-D.10.5 的两张 6 色语义 SVG 与 PNG 预览。

用法：
    "C:/Users/75672/AppData/Local/Python/pythoncore-3.14-64/python.exe" tools/generate_pcie_10_5_figures.py

产物：
    docs/B. 总线协议/D. 专用网络总线/images/10.5-cxl-*.svg
    reviews/evidence/B-D.10/10.5-cxl-*-preview.png

图内字符红线：只用 → ↓ 【落地】 【瓶颈】 【通过】 【失败】 等 Windows msyh 安全字符，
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
BLUE = "#2563eb"    # 主路径 / CPU 侧 / 综合视图 / CXL.cache
TEAL = "#0d9488"    # Endpoint / CXL 设备侧 / CXL.mem
AMBER = "#d97706"   # 桥/Switch/路由转发 / CXL.io / 中间状态提示
PURPLE = "#7c3aed"  # 译码器 Decoder / Linux 内核对象 / DAX & NUMA
GREEN = "#15803d"   # 命中放行 / 大规模落地 Type 3 / 上线闭环成功
RED = "#b91c1c"     # 生态瓶颈 Type 2 / 异常归因 / 红线提示
SLATE = "#475569"   # PCIe Gen5/6 物理层与 Flex Bus 公共基座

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
    """同时产出 SVG 与 Pillow 预览的绘图对象（沿用 10.1~10.4 生成脚本的做法）。"""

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

    def arrow(self, x1, y1, x2, y2, color, width=3, head=13, dashed=False):
        self.line(x1, y1, x2, y2, width=width, color=color, dashed=dashed)
        ang = math.atan2(y2 - y1, x2 - x1)
        p1 = (x2, y2)
        p2 = (x2 - head * math.cos(ang - 0.45), y2 - head * math.sin(ang - 0.45))
        p3 = (x2 - head * math.cos(ang + 0.45), y2 - head * math.sin(ang + 0.45))
        pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in (p1, p2, p3))
        self.parts.append(f'<polygon points="{pts}" fill="{color}"/>')
        self.draw.polygon([p1, p2, p3], fill=color)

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
# 图 1：三子协议共享同一物理链路 + Type 1/2/3 组合与落地分野
# ---------------------------------------------------------------------------
def cxl_protocols_types() -> bool:
    d = Drawing(1400, 1200)
    d.text(700, 44, "CXL 三子协议与三种设备类型：同一条链路上的动态复用与落地分野",
           25, "middle", True, maxw=1340)
    d.text(700, 78, "统一实例：0000:c1:00.0（PCIe Gen5 x8 / CXL 2.0 Type 3 内存扩展卡，256 GB DDR5）；"
                     "同一套物理层上跑三个子协议，按需组合出三种设备类型", 16, "middle", maxw=1340)

    # ---- 第一层：协议 → Flit 复用层 → 物理层基座 ----
    d.text(25, 118, "第一层：三个子协议共享同一条 PCIe Flex Bus 物理链路",
           19, "start", True, maxw=1300)

    protos = [
        (AMBER, "CXL.io", "必备地基",
         "枚举 / 配置 / 寄存器访问 / 错误上报",
         ["语义 ＝ PCIe 的配置与 I/O 语义",
          "谁发起：主机主动读写设备（主从模型）",
          "所有 CXL 设备都必须实现（含 Type 1/2/3）",
          "软件可见：lspci 里的 CXL DVSEC 能力结构"]),
        (BLUE, "CXL.cache", "一致性延伸",
         "设备缓存主机内存，硬件自动维护一致性",
         ["谁发起：设备发一致性请求，主机裁决",
          "对治：加速器的内存孤岛（免 DMA 搬运）",
          "把 CPU 核间一致性协议延伸到板级设备",
          "代价：设备端要实现完整的 snoop 响应"]),
        (TEAL, "CXL.mem", "内存上总线",
         "主机直读设备内存：CPU 普通 load/store",
         ["谁发起：主机发起，设备只是被读的内存",
          "对治：内存墙（内存像外设一样挂上总线）",
          "设备内存直接编进系统物理地址图",
          "软件可见：HDM 译码器链 + 新 NUMA 节点"]),
    ]
    px, pw, py, ph = 25, 420, 134, 196
    for i, (color, name, tag, sub, lines) in enumerate(protos):
        x = px + i * 465
        d.rect(x, py, pw, ph, color=color, fill=color, opacity=0.10)
        d.text(x + 18, py + 36, name, 20, "start", True, color=color, maxw=250)
        d.text(x + pw - 18, py + 36, tag, 13.5, "end", color=SLATE, maxw=130)
        d.text(x + 18, py + 62, sub, 14, "start", maxw=pw - 36)
        d.line(x + 16, py + 76, x + pw - 16, py + 76, 1, color=color)
        for j, line in enumerate(lines):
            d.text(x + 18, py + 104 + j * 24, line, 14, "start", maxw=pw - 36)
        d.arrow(x + pw / 2, py + ph + 2, x + pw / 2, py + ph + 18,
                color=color, width=3, head=11)

    # Flit 复用层
    fy, fh = 350, 62
    d.rect(25, fy, 1350, fh, color=SLATE, fill=SLATE, opacity=0.08, dashed=True)
    d.text(700, fy + 26, "Flit 复用层：三种协议共享同一条链路，带宽按 io / cache / mem 流量动态分配",
           15.5, "middle", True, maxw=1320)
    d.text(700, fy + 50, "Gen5 ＝ 68 B Flit（CXL 1.x / 2.0）；Gen6 ＝ 256 B FLIT 模式"
                         "（CXL 3.x 依赖它才把复用效率做上去）", 13.5, "middle", maxw=1320)
    for cx in (235, 700, 1165):
        d.arrow(cx, fy + fh + 2, cx, fy + fh + 18, color=SLATE, width=3, head=11)

    # 物理层基座
    by, bh = 432, 88
    d.rect(25, by, 1350, bh, color=SLATE, fill=SLATE, opacity=0.14)
    d.text(700, by + 30, "PCIe Gen5 / Gen6 Flex Bus 物理层基座：电气层完全复用 B-D.10.4",
           17, "middle", True, maxw=1320)
    d.text(700, by + 54, "SerDes + 均衡训练 Phase 0~3 + retimer + AER + 降速定位"
                         " —— CXL 设备插在 PCIe 插槽上，这套方法论原样适用",
           13.5, "middle", maxw=1320)
    d.text(700, by + 76, "Gen5：32 GT/s NRZ；Gen6：64 GT/s PAM4 + FEC + 256 B FLIT"
                         "（改调制被迫改包格式，见 B-D.10.4）",
           13, "middle", color=SLATE, maxw=1320)

    # ---- 第二层：三种设备类型 ----
    d.text(25, 556, "第二层：三种协议组合出三种设备类型 —— 落地难度决定命运分野",
           19, "start", True, maxw=1300)
    end_x = d.legend(25, 586, [(AMBER, "CXL.io"), (BLUE, "CXL.cache"), (TEAL, "CXL.mem")],
                     size=14, gap=30)
    d.text(end_x + 6, 586, "卡片里的彩色小块与上方协议块同色同名：用几个块就是哪种 Type",
           13.5, "start", color=SLATE, maxw=1375 - end_x - 10)

    types = [
        (SLATE, "Type 1", "io + cache", "无本地内存的加速器",
         [AMBER, BLUE],
         ("典型形态", ["智能网卡 / DPU 里的加速单元",
                       "（流表、加密上下文这类主机数据结构）"]),
         ("系统关系", ["只缓存主机内存，省掉 DMA 描述符往返",
                       "设备自身没有内存资源可分享给主机"]),
         (AMBER, "【中间态】落地少：一致性成本付了，收益有限",
          ["要付 cache 协议的一致性成本",
           "却拿不到 mem 协议的收益（无本地内存）",
           "→ 需求不刚性：真需要一致性的加速器多带内存"])),
        (RED, "Type 2", "io + cache + mem", "带本地内存的加速器（双向一致）",
         [AMBER, BLUE, TEAL],
         ("典型形态", ["GPU / 带 HBM 的 AI 加速卡",
                       "（卡上内存通常是 HBM，带宽数倍于 DDR）"]),
         ("系统关系", ["设备缓存主机内存，主机也能直读设备 HBM/DDR",
                       "训练框架里 CPU-GPU 数据交换理论上全部透明"]),
         (RED, "【瓶颈】理论最完整，但生态成熟度最低",
          ["GPU 厂商已有 NVLink / Infinity Fabric 私有方案",
           "没有动力把命脉交给开放标准",
           "→ 设备端一致性控制器最复杂，不是出货主力"])),
        (GREEN, "Type 3", "io + mem", "内存扩展设备（主机直读设备内存）",
         [AMBER, TEAL],
         ("典型形态", ["CXL 内存扩展卡（PCIe 插卡 / E1.S / E3.S）",
                       "本节实例：0000:c1:00.0，256 GB DDR5"]),
         ("系统关系", ["主机把设备内存当普通系统内存直接 load/store",
                       "OS 视角 ＝ 新 NUMA 节点；应用无感知"]),
         (GREEN, "【落地】唯一大规模出货的形态",
          ["需求最普遍（加内存），结构最简单（无 cache 协议）",
           "mem 协议设备端几乎只是“被读的内存”",
           "→ 一致性复杂度低一个量级，落地难度天差地别"])),
    ]

    chip_names = {AMBER: "CXL.io", BLUE: "CXL.cache", TEAL: "CXL.mem"}
    cy, ch, cw = 600, 400, 420
    for i, (frame, name, combo, form, chips, form_block, rel_block, verdict) in enumerate(types):
        x = px + i * 465
        d.rect(x, cy, cw, ch, color=SLATE, fill=SLATE, opacity=0.08)
        d.rect(x, cy, cw, 62, color=SLATE, fill=SLATE, opacity=0.16)
        d.text(x + 18, cy + 28, name, 20, "start", True, color=frame, maxw=180)
        d.text(x + cw - 18, cy + 28, combo, 16, "end", True, maxw=200)
        d.text(x + 18, cy + 52, form, 14, "start", maxw=cw - 36)
        # 协议组合小块
        for k, ccolor in enumerate(chips):
            chip_x = x + 18 + k * 126
            d.rect(chip_x, cy + 76, 118, 30, color=ccolor, fill=ccolor, opacity=0.16,
                   width=1.5, rx=5)
            d.text(chip_x + 59, cy + 96, chip_names[ccolor], 13, "middle", True,
                   color=ccolor, maxw=104)
        label, lines = form_block
        d.text(x + 18, cy + 134, label, 13.5, "start", True, color=SLATE, maxw=cw - 36)
        for j, line in enumerate(lines):
            d.text(x + 18, cy + 156 + j * 22, line, 14, "start", maxw=cw - 36)
        label, lines = rel_block
        d.text(x + 18, cy + 206, label, 13.5, "start", True, color=SLATE, maxw=cw - 36)
        for j, line in enumerate(lines):
            d.text(x + 18, cy + 228 + j * 22, line, 14, "start", maxw=cw - 36)
        vcolor, vtitle, vlines = verdict
        d.rect(x + 12, cy + 268, cw - 24, 118, color=vcolor, fill=vcolor, opacity=0.12)
        d.text(x + cw / 2, cy + 296, vtitle, 15, "middle", True, color=vcolor,
               maxw=cw - 48)
        for j, line in enumerate(vlines):
            d.text(x + cw / 2, cy + 322 + j * 22, line, 13.5, "middle", maxw=cw - 48)

    # ---- 结论条 ----
    d.rect(25, 1020, 1350, 84, color=GREEN, fill=GREEN, opacity=0.10)
    d.text(700, 1052, "结论：Type 3 胜出不是市场偏好，是协议复杂度账——"
                      "mem 设备端几乎只是被读的内存，cache 要设备端实现完整 snoop 响应",
           17, "middle", True, color=GREEN, maxw=1310)
    d.text(700, 1082, "读规格书第一眼：Type 几决定了它和系统的关系"
                      "（io ＝ 地基；cache ＝ 设备缓存主机内存；mem ＝ 主机直读设备内存）",
           14, "middle", maxw=1310)

    d.text(700, 1132, "读法：上半部分自上而下是“子协议 → Flit 复用层 → 物理层基座”；"
                      "下半部分三张卡片里的彩色小块与上方协议块同色同名。",
           13.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 1158, "证据边界：协议分工、Type 1/2/3 组合与 Flit 尺寸取自 CXL 规范口径；"
                      "68 B Flit / 256 B FLIT 是 Gen5 / Gen6 链路层封装单位，机制底座见 B-D.10.4。",
           13.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 1184, "落地判断（唯一大规模出货 / 生态成熟度最低）是对 2026 年前后产业现状的描述，"
                      "随产品迭代会变化；具体项目以实测与厂商规格书为准。",
           13.5, "middle", color=SLATE, maxw=1340)
    return d.save("10.5-cxl-protocols-types", "CXL 三子协议与三种设备类型关系图")


# ---------------------------------------------------------------------------
# 图 2：HDM 译码器链与 Linux 映射闭环
# ---------------------------------------------------------------------------
def cxl_hdm_decode_chain() -> bool:
    d = Drawing(1400, 1150)
    d.text(700, 44, "HDM 译码器链与 Linux 映射闭环：一次 CPU load 怎么落到卡上 DDR5",
           25, "middle", True, maxw=1340)
    d.text(700, 78, "统一实例：0000:c1:00.0（PCIe Gen5 x8 / CXL 2.0 Type 3，256 GB DDR5）；"
                     "系统物理地址窗口 0x2080000000 – 0x607fffffff（256 GB）",
           16, "middle", maxw=1340)

    # ---- 第一层：硬件五跳 ----
    d.text(25, 118, "第一层：硬件路径——五跳把一个物理地址变成卡上 DRAM 的一次读写",
           19, "start", True, maxw=1300)

    hops = [
        (BLUE, "① CPU 核", "普通 load / store 指令",
         "CPU 用普通 load 指令访问系统物理地址——与访问本地 DDR 的指令序列完全一样",
         "没有 MMIO 窗口、没有 DMA 描述符、没有 Doorbell、没有中断",
         "差别只剩性能（延迟 / 带宽），没有编程模型差异",
         "访存地址：0x2880000000", "落在 CXL 窗口内（本地 DDR 之外）"),
        (PURPLE, "② Root Decoder", "decoder0.0（主机侧）",
         "主机侧 HDM 译码器比对系统物理地址与已声明窗口 → 命中",
         "命中 ＝ 这段地址归 CXL 设备；未命中的地址留在本地 DDR / MMIO",
         "软件可见：cxl list 里的 root decoder（decoder0.0）",
         "命中窗口：0x2080000000 – 0x607fffffff", "窗口长度 0x4000000000 ＝ 256 GB"),
        (AMBER, "③ CXL.mem Flit", "PCIe Gen5 x8 链路",
         "命中后地址被封装成 CXL.mem Flit，经 Gen5 x8 链路送到设备",
         "链路层：68 B Flit 复用 io / cache / mem 三类流量（带宽动态分配）",
         "电气层原样复用 10.4：均衡训练 Phase 0~3、retimer、AER、降速定位",
         "链路：Gen5 x8（32 GT/s）", "128b/130b 编码，电气与 PCIe 无差异"),
        (PURPLE, "④ Endpoint Decoder", "decoder2.0（设备侧）",
         "设备侧译码器把系统物理地址转成设备物理地址 DPA",
         "本例：0x2880000000 − 0x2080000000 ＝ DPA 0x800000000（窗口内第 32 GB）",
         "超出 DPA 范围的访问不会静默成功——设备按错误语义上报",
         "DPA：0x0 – 0x3fffffffff", "＝ 卡上 256 GB DDR5 全容量"),
        (TEAL, "⑤ DDR5 控制器", "卡内 DRAM 颗粒",
         "卡内 DDR5 控制器按 DPA 读写 DRAM 颗粒，读出数据",
         "数据原路返回：DDR5 → Endpoint Decoder → CXL.mem Flit → Root Decoder → CPU 核",
         "本例往返约 170~250 ns；本地 DDR 约 80~140 ns",
         "延迟：约 170~250 ns", "多一跳链路 + 控制器；经 Switch 会更高"),
    ]
    ry, rh, rgap = 134, 92, 18
    for i, (color, name, role, title, d1, d2, r1, r2) in enumerate(hops):
        y = ry + i * (rh + rgap)
        d.rect(25, y, 1350, rh, color=color, fill=color, opacity=0.10)
        d.rect(25, y, 250, rh, color=color, fill=color, opacity=0.18)
        d.text(41, y + 36, name, 16, "start", True, color=color, maxw=218)
        d.text(41, y + 62, role, 13.5, "start", maxw=218)
        d.text(295, y + 32, title, 15, "start", True, maxw=670)
        d.text(295, y + 54, d1, 13.5, "start", maxw=670)
        d.text(295, y + 76, d2, 13.5, "start", maxw=670)
        d.rect(985, y + 10, 380, 72, color=color, fill=color, opacity=0.16, width=1.5)
        d.text(1001, y + 36, r1, 13.5, "start", True, maxw=350)
        d.text(1001, y + 60, r2, 13.5, "start", maxw=350)
        if i < len(hops) - 1:
            d.arrow(150, y + rh + 2, 150, y + rh + rgap - 2, color=SLATE, width=3, head=9)

    last_bottom = ry + (len(hops) - 1) * (rh + rgap) + rh      # 666
    d.arrow(700, last_bottom + 2, 700, last_bottom + 32, color=SLATE, width=3, head=11,
            dashed=True)
    d.text(716, last_bottom + 22, "HDM 译码器链配置完成 → /sys/bus/cxl 下对象出现（软件可见）",
           13.5, "start", color=SLATE, maxw=640)
    d.text(684, last_bottom + 22, "硬件路径 ↓ 软件对象", 13.5, "end", color=SLATE, maxw=300)

    # ---- 第二层：Linux 软件对象链 ----
    sy = 746
    d.text(25, 730, "第二层：同一段内存在 Linux 里的对象链（cxl list → daxctl → numactl）",
           19, "start", True, maxw=1300)

    objs = [
        (PURPLE, "memdev（mem0）",
         ["设备内存实体",
          "容量 256 GB",
          "健康遥测：ECC / 温度 / 寿命",
          "cxl list -m mem0",
          "容量不符先查 RAS 保留区"]),
        (PURPLE, "region0",
         ["译码器链组出的地址区域",
          "root + endpoint decoder",
          "起点 0x2080000000",
          "终点 0x607fffffff",
          "cxl create-region"]),
        (PURPLE, "dax0.0",
         ["DAX 框架暴露设备内存",
          "两种模式：fsdax / system-ram",
          "Type 3 标准用法：system-ram",
          "daxctl reconfigure-device",
          "--mode=system-ram"]),
        (GREEN, "NUMA Node 2",
         ["无 CPU 的内存节点",
          "numactl -H 可见",
          "延迟约 170~250 ns",
          "冷热分层：热页留本地 DDR",
          "冷页降级到 CXL 内存"]),
        (BLUE, "应用视角",
         ["free -h 容量变多",
          "伙伴系统 / 页表原样适用",
          "应用无感知（不改代码）",
          "分层错配 → 延迟毛刺",
          "查 /proc/vmstat 迁移计数"]),
    ]
    ox, ow, oh, ogap = 25, 250, 176, 25
    for i, (color, name, lines) in enumerate(objs):
        x = ox + i * (ow + ogap)
        d.rect(x, sy, ow, oh, color=color, fill=color, opacity=0.10)
        d.text(x + 14, sy + 32, name, 16, "start", True, color=color, maxw=ow - 28)
        d.line(x + 12, sy + 44, x + ow - 12, sy + 44, 1, color=color)
        for j, line in enumerate(lines):
            d.text(x + 14, sy + 68 + j * 23, line, 13, "start", maxw=ow - 28)
        if i < len(objs) - 1:
            d.arrow(x + ow + 3, sy + oh / 2, x + ow + ogap - 3, sy + oh / 2,
                    color=SLATE, width=3, head=10)

    # ---- 结论条 ----
    d.rect(25, 946, 1350, 96, color=GREEN, fill=GREEN, opacity=0.10)
    d.text(700, 980, "闭环成立：硬件译码器链（decoder0.0 → decoder2.0）与软件对象链"
                     "（mem0 → region0 → dax0.0 → Node 2）是同一件事的两面",
           17, "middle", True, color=GREEN, maxw=1310)
    d.text(700, 1010, "三层判活：lspci 看不到 → 回 10.4 查链路训练 / retimer / AER；"
                      "cxl list 空 → 查 BIOS CXL 使能、DVSEC 与代次匹配；"
                      "daxctl 上线失败 → 查 decoder / region 与 CONFIG_DEV_DAX_KMEM",
           14, "middle", maxw=1310)

    d.text(700, 1072, "读法：上半部分自上而下是一次 load 的五跳（左带＝主体、中间＝动作、右框＝关键值）；"
                      "下半部分是同一段内存在 Linux 里的对象链。",
           13.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 1098, "地址口径：窗口 0x2080000000–0x607fffffff 长度 0x4000000000 ＝ 256 GB，"
                      "与卡上 DPA 0x0–0x3fffffffff 一一对应；数值为本节教学实例。",
           13.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 1124, "延迟口径：本例直连 Gen5 x8 约 170~250 ns；本地 DDR 约 80~140 ns；"
                      "经 Switch 或池化 Fabric 会更高（正文给出 170~400 ns 的区间）。",
           13.5, "middle", color=SLATE, maxw=1340)
    return d.save("10.5-cxl-hdm-decode-chain", "CXL HDM 译码器链与 Linux 映射闭环")


if __name__ == "__main__":
    results = [cxl_protocols_types(), cxl_hdm_decode_chain()]
    if all(results):
        print("[OK] 两张 SVG 与两张 PNG 预览全部生成，无排版告警。")
    else:
        print("[FAIL] 存在排版告警，请按上面的 [WARN] 修正。")
