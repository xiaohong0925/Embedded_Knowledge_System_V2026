# -*- coding: utf-8 -*-
"""生成 B-D.10.4 的三张 6 色语义 SVG 与 PNG 预览。

用法：
    "/c/Users/75672/AppData/Local/Python/pythoncore-3.14-64/python.exe" tools/generate_pcie_10_4_figures.py

产物：
    docs/B. 总线协议/D. 专用网络总线/images/10.4-pcie-*.svg
    reviews/evidence/B-D.10/10.4-pcie-*-preview.png

图内字符红线：只用 → ↓ [OK] [FAIL] 【通过】 【失败】 等 Windows msyh 安全字符，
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
BLUE = "#2563eb"    # 主路径 / RC / 综合视图
TEAL = "#0d9488"    # Endpoint / 采集卡 / 原始硬件视图
AMBER = "#d97706"   # 桥转发 / 均衡请求 / 中间提示 / 警告
PURPLE = "#7c3aed"  # 扩展能力 AER / FLIT / 内核服务
GREEN = "#15803d"   # 训练成功 / 命中放行 / 闭环健康
RED = "#b91c1c"     # 失败 / 降速 / 误码 / 安全红线
SLATE = "#475569"   # 基座 / 公共背景边框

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
    """同时产出 SVG 与 Pillow 预览的绘图对象（沿用 10.1~10.3 生成脚本的做法）。"""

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
# 图 1：Gen4/5 链路均衡训练 Phase 0~3 双向握手
# ---------------------------------------------------------------------------
def eq_phases() -> bool:
    d = Drawing(1280, 1040)
    d.text(640, 44, "Gen4/5 链路均衡训练：Phase 0～3 双向握手（LTSSM Recovery 内完成）",
           25, "middle", True, maxw=1220)
    d.text(640, 78, "统一实例：Root Port 0000:60:02.0（RC）→ Gen4 x4 FPGA 采集卡 0000:63:00.0（EP）；"
                    "产物是每 Lane 选定的 TX Preset（P0~P10）", 16, "middle", maxw=1220)

    top, lane_h, gap = 112, 176, 10
    col_h = lane_h * 4 + gap * 3          # 734
    lx, lw = 295, 690                     # 泳道区
    rx, rw = 25, 250                      # RC 栏
    ex, ew = 1005, 250                    # EP 栏

    # ---- RC 栏（蓝）----
    d.rect(rx, top, rw, col_h, color=BLUE, fill=BLUE, opacity=0.10)
    d.text(rx + rw / 2, top + 34, "Root Port（RC）", 19, "middle", True, color=BLUE)
    d.text(rx + rw / 2, top + 62, "0000:60:02.0", 17, "middle", True)
    d.text(rx + rw / 2, top + 88, "主板 CPU 侧端口", 14, "middle")
    d.line(rx + 18, top + 106, rx + rw - 18, top + 106, 1, color=BLUE)
    rc_info = [
        ("LnkCap: 16.0GT/s, x4", None),
        ("LnkCtl2: Target 16.0GT/s", None),
        ("Phase 0：广播初始 Preset", None),
        ("Phase 2：被 EP 指挥调 TX", None),
        ("Phase 3：当“眼睛”评估 EP", None),
    ]
    for i, (txt, col) in enumerate(rc_info):
        d.text(rx + 17, top + 134 + i * 24, txt, 13.5, "start", color=col, maxw=218)

    d.rect(rx + 12, top + 268, rw - 24, 112, color=RED, fill=RED, opacity=0.12)
    d.text(rx + rw / 2, top + 294, "本例失败点", 14.5, "middle", True, color=RED)
    d.text(rx + rw / 2, top + 318, "RC 的 RX 眼图不达标", 13.5, "middle", maxw=214)
    d.text(rx + rw / 2, top + 340, "＝ 采集卡 TX → RC RX", 13.5, "middle", maxw=214)
    d.text(rx + rw / 2, top + 362, "方向信道超预算", 13.5, "middle", maxw=214)

    d.rect(rx + 12, top + 404, rw - 24, 108, color=SLATE, fill=SLATE, opacity=0.10)
    d.text(rx + rw / 2, top + 430, "RC 的 RX 端", 14, "middle", True, color=SLATE)
    d.text(rx + rw / 2, top + 456, "接收采集卡发来的信号", 13.5, "middle", maxw=214)
    d.text(rx + rw / 2, top + 480, "眼图闭合 → 判 Phase 3 失败", 13.5, "middle", maxw=214)

    d.text(rx + rw / 2, top + 560, "TS1/TS2 序列贯穿四个 Phase", 13, "middle",
           color=SLATE, maxw=224)
    d.text(rx + rw / 2, top + 584, "训练失败 → 退回 8.0 GT/s 重训", 13, "middle",
           color=SLATE, maxw=224)
    d.text(rx + rw / 2, top + 640, "LnkSta2（RC 侧记录）", 13.5, "middle", True, maxw=224)
    d.text(rx + rw / 2, top + 664, "EqualizationComplete-", 13, "middle", color=RED, maxw=224)
    d.text(rx + rw / 2, top + 686, "Phase1+ Phase2+ Phase3-", 13, "middle", color=RED, maxw=224)

    # ---- EP 栏（青）----
    d.rect(ex, top, ew, col_h, color=TEAL, fill=TEAL, opacity=0.10)
    d.text(ex + ew / 2, top + 34, "Endpoint（EP）", 19, "middle", True, color=TEAL)
    d.text(ex + ew / 2, top + 62, "0000:63:00.0", 17, "middle", True)
    d.text(ex + ew / 2, top + 88, "Gen4 x4 FPGA 采集卡", 14, "middle")
    d.line(ex + 18, top + 106, ex + ew - 18, top + 106, 1, color=TEAL)
    ep_info = [
        ("LnkCap: 16.0GT/s, x4", None),
        ("LnkSta2: EqualizationPhase3-", RED),
        ("Phase 0：按 RC 的 Preset 起步", None),
        ("Phase 2：当“眼睛”评估 RC", None),
        ("Phase 3：被 RC 指挥调 TX", None),
    ]
    for i, (txt, col) in enumerate(ep_info):
        d.text(ex + 17, top + 134 + i * 24, txt, 13.5, "start", color=col, maxw=218)

    d.rect(ex + 12, top + 268, ew - 24, 112, color=RED, fill=RED, opacity=0.12)
    d.text(ex + ew / 2, top + 294, "本例失败点", 14.5, "middle", True, color=RED)
    d.text(ex + ew / 2, top + 318, "采集卡 TX 端 Preset", 13.5, "middle", maxw=214)
    d.text(ex + ew / 2, top + 340, "换了一组又一组", 13.5, "middle", maxw=214)
    d.text(ex + ew / 2, top + 362, "仍补不回这段信道损耗", 13.5, "middle", maxw=214)

    d.rect(ex + 12, top + 404, ew - 24, 108, color=SLATE, fill=SLATE, opacity=0.10)
    d.text(ex + ew / 2, top + 430, "EP 的 TX 端", 14, "middle", True, color=SLATE)
    d.text(ex + ew / 2, top + 456, "发送方向是 EP → RC", 13.5, "middle", maxw=214)
    d.text(ex + ew / 2, top + 480, "这条链路的预算已见底", 13.5, "middle", maxw=214)

    d.text(ex + ew / 2, top + 560, "被调的是发送端 Preset", 13, "middle",
           color=SLATE, maxw=224)
    d.text(ex + ew / 2, top + 584, "（P0~P10 逐组试）", 13, "middle",
           color=SLATE, maxw=224)
    d.text(ex + ew / 2, top + 640, "LnkSta2（EP 侧记录）", 13.5, "middle", True, maxw=224)
    d.text(ex + ew / 2, top + 664, "EqualizationComplete-", 13, "middle", color=RED, maxw=224)
    d.text(ex + ew / 2, top + 686, "Phase1+ Phase2+ Phase3-", 13, "middle", color=RED, maxw=224)

    # ---- 四条泳道 ----
    def lane(idx, color, title, descs, arrows, opacity=0.08):
        y = top + idx * (lane_h + gap)
        d.rect(lx, y, lw, lane_h, color=color, fill=color, opacity=opacity)
        d.text(lx + 18, y + 32, title, 17, "start", True, color=color, maxw=655)
        yy = y + 56
        for txt, col, bold in descs:
            d.text(lx + 18, yy, txt, 14, "start", bold, color=col, maxw=655)
            yy += 21
        ay = y + 120
        for (direction, label, col, dashed) in arrows:
            d.text(lx + lw / 2, ay, label, 13, "middle", True, color=col, maxw=660)
            if direction == "right":
                d.arrow(lx + 12, ay + 12, lx + lw - 12, ay + 12, color=col,
                        width=3, dashed=dashed)
            else:
                d.arrow(lx + lw - 12, ay + 12, lx + 12, ay + 12, color=col,
                        width=3, dashed=dashed)
            ay += 28

    lane(0, BLUE, "Phase 0：RC 广播初始 Preset（P0~P10），EP 按此起步",
         [("RC 在 TS1 序列里带上初始 Preset（例：P4），EP 的发送端先按这组参数发", None, False),
          ("此刻双方都还没评估眼图，目标只是“先能通上话”", None, False)],
         [("right", "TS1（初始 Preset）  RC TX → EP RX", BLUE, False)])

    lane(1, SLATE, "Phase 1：双方交换 TS1，各自粗调 RX，建立基础链路",
         [("两端收敛 CDR/DFE 把接收端调通；目标是“能通”，不追求眼图最优", None, False),
          ("软件可见：LnkSta2 的 EqualizationPhase1+（本例通过）", None, False)],
         [("right", "TS1 双向交换  RC TX → EP RX", SLATE, False),
          ("left", "TS1 双向交换  EP TX → RC RX", SLATE, False)])

    lane(2, AMBER, "Phase 2：EP 当“眼睛”，评估 RC 发来的眼图 → 请求 RC 调 TX Preset",
         [("EP 测量 RC 方向的 RX 眼图，请求 RC 换 Preset（“换 P7 发一次我看看”），直到眼图最优", None, False),
          ("被调的是下链路 RC TX → EP RX；软件可见：EqualizationPhase2+（本例通过）", None, False)],
         [("left", "请求 Preset（EP → RC）", AMBER, True),
          ("right", "按新 Preset 重发（RC → EP）", BLUE, False)])

    lane(3, RED, "Phase 3 [FAIL]：RC 当“眼睛”，评估 EP 发来的眼图 → 请求 EP 调 TX Preset",
         [("角色互换：RC 测量 EP 方向的 RX 眼图，指挥 EP 的发送端 Preset", None, False),
          ("本例：采集卡 TX → 主板 RC RX 方向眼图始终不达标，训练卡在这一段", None, False)],
         [("right", "请求 Preset（RC → EP）", AMBER, False),
          ("left", "EP 按新 Preset 重发（EP → RC）：眼图仍不达标", RED, False)],
         opacity=0.10)

    # ---- 结论条 ----
    d.rect(25, 866, 1230, 96, color=RED, fill=RED, opacity=0.10)
    d.text(640, 896, "结论：Phase 3 失败 ＝ 采集卡 TX → 主板 RC RX 方向信道不达标，训练卡在这一段",
           17, "middle", True, color=RED, maxw=1190)
    d.text(640, 922, "后果：LnkSta2 记 EqualizationComplete- / EqualizationPhase3-，"
                     "双方退回 8.0 GT/s 重新训练", 14, "middle", maxw=1190)
    d.text(640, 946, "软件只能从 LnkSta2 的四个位 + AER 计数 + dmesg 日志反推卡在哪一段；"
                     "单看 LnkSta 只会得到“降速了”", 14, "middle", maxw=1190)

    d.text(640, 992, "读法：左栏 RC、右栏 EP，中间四条泳道按时间自上而下；"
                     "箭头方向表示该 Phase 里谁在指挥谁、谁在被调整。", 13.5, "middle",
           color=SLATE, maxw=1220)
    d.text(640, 1016, "preset ＝ Gen3+ 标准化的 11 组发送端均衡参数（P0~P10），"
                      "即 FFE 在 PCIe 里的具体形态；机制底座见 B-F.16.1。", 13.5, "middle",
           color=SLATE, maxw=1220)
    return d.save("10.4-pcie-eq-phases", "Gen4/5 链路均衡训练 Phase 0～3 双向握手")


# ---------------------------------------------------------------------------
# 图 2：降速定位的多字段五源证据链与决策树
# ---------------------------------------------------------------------------
def downgrade_evidence() -> bool:
    d = Drawing(1400, 990)
    d.text(700, 42, "PCIe 降速定位：多字段五源证据链与决策树", 25, "middle", True, maxw=1340)
    d.text(700, 76, "统一实例：Root Port 0000:60:02.0 → Gen4 x4 FPGA 采集卡 0000:63:00.0；"
                    "入口只有 LnkSta 与 LnkCap 的对比", 16, "middle", maxw=1340)

    # 入口
    d.rect(380, 102, 640, 76, color=SLATE, fill=SLATE, opacity=0.12)
    d.text(700, 134, "入口：发现降速（LnkSta < LnkCap）", 18, "middle", True, color=SLATE, maxw=600)
    d.text(700, 162, "唯一入口是这两个字段的对比；单看 LnkSta 或单看 dmesg 都不能定性",
           14.5, "middle", maxw=600)

    # 分支连线
    d.line(700, 178, 700, 202, 2, color=SLATE)
    d.line(185, 202, 1215, 202, 2, color=SLATE)
    for cx in (185, 700, 1215):
        d.line(cx, 202, cx, 226, 2, color=SLATE)

    col_y, col_h = 226, 586
    lx, lw = 25, 320
    mx, mw = 365, 670
    rxx, rw = 1055, 320

    # ---- 左分支①：宽度降级 ----
    d.rect(lx, col_y, lw, col_h, color=TEAL, fill=TEAL, opacity=0.08)
    d.rect(lx, col_y, lw, 66, color=TEAL, fill=TEAL, opacity=0.16)
    d.text(lx + lw / 2, col_y + 30, "分支① 宽度降级", 18, "middle", True, color=TEAL, maxw=300)
    d.text(lx + lw / 2, col_y + 54, "Width x4 → x1（速率正常）", 14, "middle", maxw=300)
    left_items = [
        "查：插槽实际接线",
        "查：BIOS Bifurcation（x16 拆 4×x4）",
        "查：设备树/固件的 Lane 映射",
        "查：金手指触点与连接器",
        "Lane 断一根，宽度就减半",
        "判据：Phase 全 + 且 AER 计数为 0",
        "→ 是接线/配置问题，不是 SI",
    ]
    for i, txt in enumerate(left_items):
        d.text(lx + 18, col_y + 110 + i * 30, txt, 14, "start", maxw=290)
    d.rect(lx + 14, col_y + 340, lw - 28, 96, color=GREEN, fill=GREEN, opacity=0.12)
    d.text(lx + lw / 2, col_y + 368, "本例：宽度 x4（OK）", 14.5, "middle", True,
           color=GREEN, maxw=280)
    d.text(lx + lw / 2, col_y + 394, "不走这条分支，直接进分支②", 13.5, "middle", maxw=280)
    d.text(lx + lw / 2, col_y + 418, "（LnkSta: Width x4，未降宽）", 13, "middle", maxw=280)
    d.text(lx + lw / 2, col_y + 480, "宽度与速率是两条独立证据", 13, "middle",
           color=SLATE, maxw=300)
    d.text(lx + lw / 2, col_y + 504, "必须分开读，不能混成一句“降级”", 13, "middle",
           color=SLATE, maxw=300)

    # ---- 中分支②：速率降级（五源证据）----
    d.rect(mx, col_y, mw, col_h, color=BLUE, fill=BLUE, opacity=0.06)
    d.rect(mx, col_y, mw, 66, color=BLUE, fill=BLUE, opacity=0.16)
    d.text(mx + mw / 2, col_y + 30, "分支② 速率降级（16 GT/s → 8 GT/s）", 18, "middle",
           True, color=BLUE, maxw=640)
    d.text(mx + mw / 2, col_y + 54, "本例主路径：宽度 OK、速率降一代 → 五个证据源逐个交叉核验",
           14, "middle", maxw=640)

    rows = [
        (BLUE, "① 两端 LnkCap / LnkSta：先排对端能力瓶颈",
         "读法：RC 与 EP 两端都要读；只读一端会把“对端只支持 Gen3”误判成 SI 故障",
         "本例：两端 LnkCap 均为 16.0 GT/s x4 → 能力瓶颈排除"),
        (AMBER, "② LnkCap2 / LnkCtl2：排固件或 Target Speed 主动限速",
         "LnkCtl2 的 Target Link Speed 被写成 8.0 GT/s 时，链路根本没去试 16 GT/s",
         "本例：LnkCtl2 = 16.0 GT/s → 主动限速这条排除"),
        (RED, "③ LnkSta2：定 Phase 1/2/3 卡点（本例 EqualizationPhase3-）",
         "四个位：EqualizationComplete / Phase1 / Phase2 / Phase3；Phase3- ＝ EP 发送方向不达标",
         "本例：Phase1+ Phase2+ Phase3- EqComplete- → 卡在 RC 指挥 EP 调 TX Preset"),
        (PURPLE, "④ AER sysfs：aer_dev_correctable 判信道劣化趋势",
         "Corrected 计数（RxErr / BadTLP）持续上涨 ＝ 信道劣化的旁证；Corrected 看趋势",
         "本例：RxErr 1523、BadTLP 87 → 连 8 GT/s 都跑不稳"),
        (TEAL, "⑤ dmesg：核对 AER 报错与内核重训/插拔现场",
         "看 AER Corrected/Uncorrectable 报错、pciehp 或 quirks 重训记录",
         "本例：pcieport 0000:60:02.0: AER: Corrected error received: 0000:63:00.0"),
    ]
    ry = col_y + 76
    for color, title, line2, line3 in rows:
        d.rect(mx + 10, ry, mw - 20, 96, color=color, fill=color, opacity=0.12)
        d.text(mx + 26, ry + 28, title, 16, "start", True, color=color, maxw=620)
        d.text(mx + 26, ry + 54, line2, 13.5, "start", maxw=620)
        d.text(mx + 26, ry + 78, line3, 13.5, "start", maxw=620)
        ry += 102

    # ---- 右分支③：偶发降速 ----
    d.rect(rxx, col_y, rw, col_h, color=AMBER, fill=AMBER, opacity=0.08)
    d.rect(rxx, col_y, rw, 66, color=AMBER, fill=AMBER, opacity=0.16)
    d.text(rxx + rw / 2, col_y + 30, "分支③ 偶发降速", 18, "middle", True, color=AMBER, maxw=300)
    d.text(rxx + rw / 2, col_y + 54, "重启后恢复 16 GT/s", 14, "middle", maxw=300)
    right_items = [
        "查：PHY 供电纹波",
        "查：高温下 jitter 恶化",
        "查：REFCLK 精度与 SSC 匹配",
        "查：连接器插损与接触",
        "判据：dmesg 无 retrain 但速率反复跳",
        "→ 典型是环境问题，不是协商问题",
    ]
    for i, txt in enumerate(right_items):
        d.text(rxx + 18, col_y + 110 + i * 30, txt, 14, "start", maxw=290)
    d.rect(rxx + 14, col_y + 340, rw - 28, 96, color=GREEN, fill=GREEN, opacity=0.12)
    d.text(rxx + rw / 2, col_y + 368, "本例：降速稳定复现", 14.5, "middle", True,
           color=GREEN, maxw=280)
    d.text(rxx + rw / 2, col_y + 394, "不走这条分支", 13.5, "middle", maxw=280)
    d.text(rxx + rw / 2, col_y + 418, "（每次上电都停在 8.0 GT/s）", 13, "middle", maxw=280)
    d.text(rxx + rw / 2, col_y + 480, "偶发 vs 稳定，是两类工单", 13, "middle",
           color=SLATE, maxw=300)
    d.text(rxx + rw / 2, col_y + 504, "前者先查环境，后者先查信道", 13, "middle",
           color=SLATE, maxw=300)

    # ---- 底部红线 ----
    d.rect(25, 832, 1350, 66, color=RED, fill=RED, opacity=0.10)
    d.text(700, 858, "红线：单字段不能直接定性——LnkSta 只说“降速了”，LnkSta2 才说“卡在哪个 Phase”",
           17, "middle", True, color=RED, maxw=1310)
    d.text(700, 884, "五源互相印证（能力 / 主动限速 / Phase 卡点 / AER 趋势 / dmesg 现场），"
                     "才能把“降速”落到具体信道与具体方向", 14.5, "middle", maxw=1310)

    d.text(700, 930, "读法：顶部入口 → 三条分支；本例走中间分支，五个证据源自上而下逐个排除或实锤。",
           13.5, "middle", color=SLATE, maxw=1340)
    d.text(700, 956, "证据边界：字段名与取值形态取自 lspci -vvvv 的 LnkCap/LnkSta/LnkCap2/LnkCtl2/LnkSta2 解码，"
                     "数值为本篇教学实例。", 13.5, "middle", color=SLATE, maxw=1340)
    return d.save("10.4-pcie-downgrade-evidence", "PCIe 降速定位的五源证据链与决策树")


# ---------------------------------------------------------------------------
# 图 3：Gen6 三大变革的物理因果链与 256 B FLIT 结构
# ---------------------------------------------------------------------------
def gen6_flit_chain() -> bool:
    d = Drawing(1400, 940)
    d.text(700, 42, "PCIe Gen6 三大变革的物理因果链与 256 B FLIT 结构", 25, "middle", True, maxw=1340)
    d.text(700, 76, "改调制方式这一件事，被迫牵动了包格式与纠错机制两处；"
                    "对软件仍然透明（TLP 语义 / 配置空间 / BAR / MSI 原样保留）", 16, "middle", maxw=1340)

    # ---- 上半：四步因果链 ----
    boxes = [
        (RED, "① NRZ 撞墙",
         ["64 GT/s → Nyquist 32 GHz", "板材与连接器插损失控", "任何 Preset 组合都补不回来"],
         "Gen4/5 的老路（单纯提频）", "在 64 GT/s 走不通"),
        (BLUE, "② 改 PAM4",
         ["波特率留在 32 GBd（Nyquist 16 GHz）", "4 电平带 2 bit → 带宽翻倍",
          "电平间距缩到 1/3 → SNR 掉约 9.5 dB"],
         "频率不动，带宽翻倍", "代价全部落在信噪比上"),
        (AMBER, "③ 裸误码暴涨",
         ["裸误码率 10^-4 ~ 10^-6 量级", "重传变成常态 → 带宽被重传吃掉",
          "CRC + 链路层重传兜不住"],
         "→ 强制引入 FEC", "从“可选”变成“必选”"),
        (PURPLE, "④ 改 256 B 定长 FLIT",
         ["给 FEC/CRC 一个固定纠错块边界", "流控与重传按定长单元大幅简化",
          "上层 TLP 语义对软件完全透明"],
         "FLIT ＝ Flow Control Unit", "物理/链路层的内部封装"),
    ]
    bx, bw, by, bh = 25, 310, 108, 236
    for i, (color, title, lines, chip1, chip2) in enumerate(boxes):
        x = bx + i * 340
        d.rect(x, by, bw, bh, color=color, fill=color, opacity=0.10)
        d.text(x + 16, by + 34, title, 18, "start", True, color=color, maxw=bw - 32)
        for j, line in enumerate(lines):
            d.text(x + 16, by + 66 + j * 24, line, 14, "start", maxw=bw - 32)
        d.rect(x + 12, by + 150, bw - 24, 72, color=color, fill=color, opacity=0.20)
        d.text(x + bw / 2, by + 178, chip1, 14, "middle", True, maxw=bw - 40)
        d.text(x + bw / 2, by + 202, chip2, 13.5, "middle", maxw=bw - 40)
        if i < 3:
            d.arrow(x + bw + 5, by + bh / 2, x + bw + 25, by + bh / 2, color=SLATE, width=3, head=11)

    # ---- 下半：256 B FLIT 字节布局 ----
    d.text(25, 384, "256 B FLIT 字节布局：定长块给 FEC 与 CRC 一个固定边界", 19, "start", True, maxw=1340)

    bar_x, bar_y, bar_w, bar_h = 25, 400, 1350, 64
    segs = [
        (236, BLUE, "236 B TLP 载荷（变长 TLP 被打包进定长 FLIT）"),
        (6, AMBER, ""),
        (8, TEAL, ""),
        (6, PURPLE, ""),
    ]
    widths = [1245, 32, 42, 31]
    cur = bar_x
    for (nbytes, color, label), w in zip(segs, widths):
        d.rect(cur, bar_y, w, bar_h, color=color, fill=color, opacity=0.16)
        if label:
            d.text(cur + w / 2, bar_y + 40, label, 17, "middle", True, color=color, maxw=w - 20)
        cur += w
    d.text(bar_x, 490, "等比条：256 B ＝ 236 B TLP + 6 B DLP + 8 B CRC + 6 B FEC（四段合计正好 256 B）",
           13.5, "start", color=SLATE, maxw=1340)

    d.legend(25, 522, [
        (BLUE, "236 B TLP 载荷"),
        (AMBER, "6 B DLP（链路层 ACK/NAK 与流控）"),
        (TEAL, "8 B CRC（检错）"),
        (PURPLE, "6 B FEC（纠错）"),
    ], size=14, gap=36)

    d.text(25, 562, "尾部 20 B（DLP + CRC + FEC）放大显示：三层误码兜底各占一段", 16, "start",
           True, maxw=900)
    big_y, big_h = 576, 76
    big = [
        (405, AMBER, "6 B DLP", "链路层 ACK/NAK 与流控信息"),
        (540, TEAL, "8 B CRC", "检错：FEC 纠不过来的残余错误"),
        (405, PURPLE, "6 B FEC", "纠错：3 路交织，实时纠正零星误码"),
    ]
    cur = bar_x
    for w, color, name, role in big:
        d.rect(cur, big_y, w, big_h, color=color, fill=color, opacity=0.14)
        d.text(cur + w / 2, big_y + 32, name, 17, "middle", True, color=color, maxw=w - 20)
        d.text(cur + w / 2, big_y + 58, role, 13.5, "middle", maxw=w - 20)
        cur += w

    # ---- 三层误码兜底 ----
    d.text(25, 692, "三层误码兜底：FEC 纠错 → CRC 检错 → FLIT 粒度重放", 19, "start", True, maxw=1340)
    layers = [
        (GREEN, 25, 410, "第 1 层：3 路交织 FEC 纠错",
         "硬件实时纠正零星误码，不触发重传", "把裸误码率 10^-4 压回可工作区间"),
        (AMBER, 485, 410, "第 2 层：8 B CRC 检错",
         "FEC 纠不过来的残余错误在这里被发现", "检出即进入重放流程"),
        (BLUE, 945, 430, "第 3 层：FLIT 粒度重放",
         "NAK 后按 FLIT 整块重传，边界可预测", "残余误码率压回 10^-12 目标线以下"),
    ]
    ly, lh = 710, 112
    for color, x, w, title, line1, line2 in layers:
        d.rect(x, ly, w, lh, color=color, fill=color, opacity=0.12)
        d.text(x + 16, ly + 32, title, 16, "start", True, color=color, maxw=w - 32)
        d.text(x + 16, ly + 62, line1, 13.5, "start", maxw=w - 32)
        d.text(x + 16, ly + 86, line2, 13.5, "start", maxw=w - 32)
    d.arrow(441, ly + lh / 2, 479, ly + lh / 2, color=SLATE, width=3, head=11)
    d.arrow(901, ly + lh / 2, 939, ly + lh / 2, color=SLATE, width=3, head=11)

    d.text(700, 860, "读法：上半部分是“为什么必须改”的因果链（自左向右），"
                     "下半部分是“改成什么样”的字节布局与三层兜底。", 13.5, "middle",
           color=SLATE, maxw=1340)
    d.text(700, 886, "对软件的影响：事务层 TLP 语义、配置空间、BAR、MSI 全部不变；"
                     "FEC 引入固定延迟，这是 Gen6 链路延迟略高于 Gen5 的原因。", 13.5, "middle",
           color=SLATE, maxw=1340)
    d.text(700, 912, "数值口径：64 GT/s PAM4 ＝ 32 GBd 波特率；SNR 损失约 9.5 dB、裸误码率 10^-4 量级与 "
                     "256 B FLIT 段划分为规范口径的工程近似，机制底座见 B-F.16.1。", 13.5, "middle",
           color=SLATE, maxw=1340)
    return d.save("10.4-pcie-gen6-flit-chain", "PCIe Gen6 三大变革因果链与 256 B FLIT 结构")


if __name__ == "__main__":
    results = [eq_phases(), downgrade_evidence(), gen6_flit_chain()]
    if all(results):
        print("[OK] 三张 SVG 与三张 PNG 预览全部生成，无排版告警。")
    else:
        print("[FAIL] 存在排版告警，请按上面的 [WARN] 修正。")
