"""生成组员 C 的答辩页（4 页 + 封面）。

素材：docs/figures/ 下由真实演示环境截图得到的图片。
数据：docs/验收记录.md、training/README.md（joint-03 独立测试结论）。

用法：
    .venv\\Scripts\\python.exe tools\\make_defense_ppt.py
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt
from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
FIGURES = ROOT / "docs" / "figures"
OUT_DIR = ROOT / "docs" / "答辩"
OUT = OUT_DIR / "C-测试与实验分析.pptx"

FONT = "Microsoft YaHei"
INK = RGBColor(0x0F, 0x17, 0x2A)
SOFT = RGBColor(0x47, 0x55, 0x69)
MUTED = RGBColor(0x64, 0x74, 0x8B)
TEAL = RGBColor(0x0F, 0x6F, 0x78)
TEAL_DARK = RGBColor(0x0B, 0x58, 0x60)
TEAL_SOFT = RGBColor(0xE6, 0xF4, 0xF5)
ORANGE = RGBColor(0xC2, 0x41, 0x0C)
ORANGE_SOFT = RGBColor(0xFF, 0xF1, 0xE6)
GREEN = RGBColor(0x15, 0x80, 0x3D)
GREEN_SOFT = RGBColor(0xDC, 0xFC, 0xE7)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PAGE_BG = RGBColor(0xF4, 0xF7, 0xF9)
LINE = RGBColor(0xD8, 0xE1, 0xE8)

W, H = Inches(13.333), Inches(7.5)


def set_run(run, size: float, color=INK, bold=False, italic=False) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = FONT
    run.font.color.rgb = color
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = etree.SubElement(rpr, qn("a:ea"))
    ea.set("typeface", FONT)


def add_text(
    slide,
    left,
    top,
    width,
    height,
    text,
    *,
    size=18,
    color=INK,
    bold=False,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    spacing=1.15,
):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    lines = str(text).split("\n")
    for index, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.line_spacing = spacing
        paragraph.space_after = Pt(0)
        run = paragraph.add_run()
        run.text = line
        set_run(run, size, color, bold)
    return box


def add_rect(slide, left, top, width, height, fill, *, line=None, radius=False, shadow=False):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(1)
    if radius:
        shape.adjustments[0] = 0.08
    if not shadow:
        shape.shadow.inherit = False
    return shape


def add_card(slide, left, top, width, height, title, body, accent=TEAL):
    add_rect(slide, left, top, width, height, WHITE, line=LINE, radius=True)
    add_rect(slide, left, top, Inches(0.09), height, accent, radius=False)
    add_text(slide, left + Inches(0.3), top + Inches(0.22), width - Inches(0.5), Inches(0.4), title, size=16, bold=True)
    add_text(slide, left + Inches(0.3), top + Inches(0.68), width - Inches(0.5), height - Inches(0.85), body, size=12.5, color=SOFT, spacing=1.3)


def add_footer(slide, page: str, label: str = "AquaScope · 组员 C · 系统测试与实验分析"):
    add_rect(slide, 0, H - Inches(0.45), W, Inches(0.45), WHITE)
    add_text(slide, Inches(0.6), H - Inches(0.4), Inches(9), Inches(0.3), label, size=10.5, color=MUTED)
    add_text(slide, W - Inches(1.2), H - Inches(0.4), Inches(0.6), Inches(0.3), page, size=10.5, color=MUTED, align=PP_ALIGN.RIGHT)


def new_slide(prs, number: str, label: str | None = None):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(slide, 0, 0, W, H, PAGE_BG)
    add_footer(slide, number, label or "AquaScope · 组员 C · 系统测试与实验分析")
    return slide


def build() -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ 封面
    cover = prs.slides.add_slide(prs.slide_layouts[6])
    add_rect(cover, 0, 0, W, H, TEAL_DARK)
    add_rect(cover, 0, Inches(4.55), W, Inches(2.95), RGBColor(0x08, 0x3F, 0x45))
    add_text(cover, Inches(0.9), Inches(0.95), Inches(4), Inches(0.4), "AQUASCOPE  ·  课程项目", size=13, color=RGBColor(0xA7, 0xD8, 0xD9), bold=True)
    add_text(cover, Inches(0.9), Inches(1.55), Inches(11.5), Inches(1.1), "测试与实验分析", size=48, color=WHITE, bold=True)
    add_text(cover, Inches(0.9), Inches(2.75), Inches(11.2), Inches(1.0), "把 A 的接口和 B 的页面组合成一套可复现的演示环境，\n并对负样本误检做逐图记录", size=19, color=RGBColor(0xD7, 0xEE, 0xEF), spacing=1.4)
    add_text(cover, Inches(0.9), Inches(4.85), Inches(5), Inches(0.35), "组员 C", size=15, color=WHITE, bold=True)
    add_text(cover, Inches(0.9), Inches(5.25), Inches(9.5), Inches(0.85), "环境复现 · 一键启停 · 持续集成 · 端到端测试 · 真实验收", size=13.5, color=RGBColor(0xBF, 0xE3, 0xE4))
    add_text(cover, Inches(0.9), Inches(6.35), Inches(11), Inches(0.4), "2026-12-21 ｜ feat/c-testing ｜ joint-07 / 11 / 13 路由级联 ｜ 阈值 0.75", size=11.5, color=RGBColor(0x9F, 0xC9, 0xCA))

    # ------------------------------------------------------- 2. 可复现环境
    slide = new_slide(prs, "02")
    add_text(slide, Inches(0.6), Inches(0.5), Inches(10), Inches(0.5), "一套可复现的演示环境", size=30, bold=True)
    add_text(slide, Inches(0.6), Inches(1.1), Inches(11.5), Inches(0.5), "三条命令覆盖普通测试、CPU 演示与显卡演示；脚本只停止自己启动的进程", size=13.5, color=SOFT)

    cards = [
        ("环境复现  setup.ps1", "检查 Python 3.12 / uv / Node / npm\n复用 requirements-lock.txt、package-lock.json\n还原三个权重并校验 SHA-256，输出环境报告"),
        ("一键启停  start.ps1", "先查端口：占用时打印 PID 与换端口示例\n等待 /api/health 与页面就绪再打印地址\n-Stop 只停止本脚本启动的进程"),
        ("自动检查  ci.ps1", "与 GitHub Actions 同序：后端接口 → 组件 → 构建 → 端到端\n失败标出具体步骤并返回 1\n支持 -SimulateFailure 演练"),
        ("验收与回归  acceptance.ps1", "六张样图 + 八张负样本逐张调用真实接口\n校验计数、坐标、id、阈值与错误体\nPlaywright 核对页面计数与接口一致"),
    ]
    for index, (title, body) in enumerate(cards):
        col = index % 2
        row = index // 2
        add_card(
            slide,
            Inches(0.6) + col * Inches(6.15),
            Inches(1.75) + row * Inches(2.15),
            Inches(5.75),
            Inches(1.85),
            title,
            body,
        )

    add_rect(slide, Inches(0.6), Inches(6.28), Inches(12.1), Inches(0.62), TEAL_SOFT, line=RGBColor(0xBF, 0xE0, 0xE2), radius=True)
    add_text(slide, Inches(0.95), Inches(6.4), Inches(11.4), Inches(0.4), "四层测试全部通过：后端接口 26 项 ｜ 前端组件 26 项 ｜ 端到端 14 项 ｜ 真实链路页面计数 14/14", size=13, color=TEAL, bold=True)

    # --------------------------------------------------------- 3. 负样本
    slide = new_slide(prs, "03")
    add_text(slide, Inches(0.6), Inches(0.5), Inches(11.5), Inches(0.5), "八张纯负样本：6 张产生 10 个误检框", size=30, bold=True)
    add_text(slide, Inches(0.6), Inches(1.1), Inches(11.8), Inches(0.4), "joint-03 独立测试（Faster R-CNN + 分类网络，333 张测试图）", size=13.5, color=SOFT)

    stats = [
        ("8", "张纯负样本", "真值 0 个目标", TEAL),
        ("6", "张出现误检", "占 75%", ORANGE),
        ("10", "个误检框", "平均 1.7 框/张", ORANGE),
    ]
    for index, (value, label, note, color) in enumerate(stats):
        left = Inches(0.6) + index * Inches(2.55)
        add_rect(slide, left, Inches(1.8), Inches(2.3), Inches(2.55), WHITE, line=LINE, radius=True)
        add_rect(slide, left, Inches(1.8), Inches(2.3), Inches(0.09), color)
        add_text(slide, left + Inches(0.25), Inches(2.05), Inches(1.9), Inches(0.9), value, size=44, bold=True, color=color)
        add_text(slide, left + Inches(0.25), Inches(3.0), Inches(1.9), Inches(0.35), label, size=14, bold=True)
        add_text(slide, left + Inches(0.25), Inches(3.42), Inches(1.9), Inches(0.5), note, size=11, color=MUTED)

    add_rect(slide, Inches(8.55), Inches(1.8), Inches(4.2), Inches(4.35), WHITE, line=LINE, radius=True)
    add_text(slide, Inches(8.85), Inches(2.0), Inches(3.6), Inches(0.4), "怎么读这组数字", size=15, bold=True, color=TEAL)
    bullets = [
        "负样本真值为 0 个目标，任何保留框都算误检。",
        "误检主要来自气泡边缘、纤维、灰尘与失焦背景。",
        "负样本不参与调参，只用于独立误检检查。",
        "本地复跑（joint-07/11/13 + 占位样图）：1/8 张、1 个框；模型不同，不与 joint-03 混比。",
        "逐图编号记录见 docs/验收记录.md 与 docs/acceptance/。",
    ]
    top = Inches(2.5)
    for index, bullet in enumerate(bullets):
        add_text(slide, Inches(8.85), top, Inches(0.3), Inches(0.35), f"{index + 1}", size=12, bold=True, color=ORANGE)
        add_text(slide, Inches(9.15), top, Inches(3.4), Inches(0.7), bullet, size=11, color=SOFT, spacing=1.25)
        top += Inches(0.72) if index != 1 else Inches(0.86)

    add_rect(slide, Inches(0.6), Inches(4.55), Inches(7.65), Inches(1.6), TEAL_SOFT, line=RGBColor(0xBF, 0xE0, 0xE2), radius=True)
    add_text(slide, Inches(0.9), Inches(4.75), Inches(7.1), Inches(0.4), "同批测试的整图指标", size=13, bold=True, color=TEAL)
    add_text(slide, Inches(0.9), Inches(5.15), Inches(7.1), Inches(0.8), "333 张整图 AP50 0.8095 ｜ 精确率 82.72% ｜ 召回率 75.11% ｜ 计数 MAE 0.652 个目标/图\n205 张计数正确；924 个目标中漏检 230、误检 145（其中 31 个与标注干扰物重合）", size=11, color=SOFT, spacing=1.35)

    add_text(slide, Inches(0.6), Inches(6.55), Inches(11.8), Inches(0.4), "结论：误检集中在背景伪影；单独统计负样本，才能避免“总体 AP 尚可”掩盖零目标场景的问题。", size=12.5, bold=True, color=INK)

    # ----------------------------------------------------- 4. 误检的呈现
    slide = new_slide(prs, "04")
    add_text(slide, Inches(0.6), Inches(0.5), Inches(11.5), Inches(0.5), "系统如何呈现一个误检", size=30, bold=True)
    add_text(slide, Inches(0.6), Inches(1.08), Inches(11.8), Inches(0.4), "纯负样本 n-04：气泡边缘被识别为 1 个目标；页面同时提供人工复核入口", size=13.5, color=SOFT)

    shot = FIGURES / "negative-false-positive.png"
    if shot.exists():
        add_rect(slide, Inches(0.6), Inches(1.55), Inches(8.0), Inches(5.1), WHITE, line=LINE)
        slide.shapes.add_picture(str(shot), Inches(1.0), Inches(1.62), width=Inches(7.2))
    else:
        add_text(slide, Inches(0.8), Inches(2.0), Inches(6), Inches(0.5), "（缺少截图：先运行 tools/capture-defense-shots）", size=14, color=ORANGE)

    panel_x = Inches(8.85)
    add_rect(slide, panel_x, Inches(1.55), Inches(3.95), Inches(4.05), WHITE, line=LINE, radius=True)
    add_text(slide, panel_x + Inches(0.3), Inches(1.75), Inches(3.4), Inches(0.4), "页面上能直接看到", size=14, bold=True, color=TEAL)

    rows = [
        ("① 框的颜色与标签", "绿色目标 / 橙色干扰；负样本上的绿框即为误检"),
        ("② 分数与复核器", "score 1.00、verifier joint-11，可定位到具体框"),
        ("③ 阈值与尺寸", "threshold 0.75、原图 640×480，页面按接口值显示"),
        ("④ 人工复核", "切“绘框标记”补框 → 待复核 +1，不改变自动计数"),
        ("⑤ 失败不伪装", "4xx/5xx 显示状态与 detail，计数保持 “—”，从不显示 0"),
    ]
    top = Inches(2.25)
    for title, body in rows:
        add_text(slide, panel_x + Inches(0.3), top, Inches(3.4), Inches(0.28), title, size=11, bold=True, color=INK)
        add_text(slide, panel_x + Inches(0.3), top + Inches(0.28), Inches(3.4), Inches(0.5), body, size=10, color=SOFT, spacing=1.25)
        top += Inches(0.64)

    add_text(slide, panel_x, Inches(5.8), Inches(3.95), Inches(0.85), "改进方向：按复核器分组统计误检；把气泡、纤维、失焦背景加入负样本训练与阈值复核。", size=10.5, color=ORANGE, spacing=1.3)

    # ----------------------------------------------------- 5. 结论与待办
    slide = new_slide(prs, "05")
    add_text(slide, Inches(0.6), Inches(0.5), Inches(11.5), Inches(0.5), "验收结论与待办", size=30, bold=True)

    add_rect(slide, Inches(0.6), Inches(1.35), Inches(5.9), Inches(4.9), WHITE, line=LINE, radius=True)
    add_text(slide, Inches(0.95), Inches(1.6), Inches(5.2), Inches(0.4), "已完成", size=16, bold=True, color=GREEN)
    done = [
        "环境复现：test / demo / demo -Cuda 三种模式，锁文件 + 权重 + GPU 自检",
        "一键启停：端口冲突提示、就绪等待、超时日志、只停自己的进程",
        "CI 四步全绿；故障演练能标出失败步骤并返回 1",
        "端到端 14 项：上传、绘框、复核、换图、503/415/400、网络失败",
        "真实验收：六张样图 58 个目标、八张负样本 1/8 张 1 框，页面计数 14/14 一致",
        "干净检出演练：安装 28 s，首次启动 8.3 s，复启 4.1 s",
    ]
    top = Inches(2.1)
    for item in done:
        add_text(slide, Inches(0.95), top, Inches(0.25), Inches(0.3), "✓", size=13, bold=True, color=GREEN)
        add_text(slide, Inches(1.25), top, Inches(4.95), Inches(0.7), item, size=11.5, color=SOFT, spacing=1.25)
        top += Inches(0.66)

    add_rect(slide, Inches(6.8), Inches(1.35), Inches(5.95), Inches(4.9), WHITE, line=LINE, radius=True)
    add_text(slide, Inches(7.15), Inches(1.6), Inches(5.2), Inches(0.4), "待演示机复核", size=16, bold=True, color=ORANGE)
    todo = [
        "用组长提供的六张真实预览图替换占位图，重跑 acceptance.ps1 -WithBrowser",
        "CUDA 环境：setup.ps1 -Mode demo -Cuda 后确认 model_loaded=true、device=cuda",
        "逐图误检与耗时记录回填 docs/验收记录.md，差异交 A/B 负责人",
        "演示前用 demo 模式完整走一遍讲稿中的 7 个步骤",
    ]
    top = Inches(2.1)
    for index, item in enumerate(todo, start=1):
        add_text(slide, Inches(7.15), top, Inches(0.3), Inches(0.3), f"{index}", size=12, bold=True, color=ORANGE)
        add_text(slide, Inches(7.45), top, Inches(5.05), Inches(0.8), item, size=11.5, color=SOFT, spacing=1.25)
        top += Inches(0.78)

    add_rect(slide, Inches(0.6), Inches(6.45), Inches(12.15), Inches(0.55), TEAL_SOFT, line=RGBColor(0xBF, 0xE0, 0xE2), radius=True)
    add_text(slide, Inches(0.95), Inches(6.55), Inches(11.5), Inches(0.35), "交付：scripts/ 五个脚本 ｜ .github/workflows/ci.yml ｜ frontend/e2e/ ｜ docs/ 五份文档 ｜ samples/ 六样图 + 八负样本", size=11, color=TEAL, bold=True)

    prs.save(str(OUT))
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"saved {path}")
