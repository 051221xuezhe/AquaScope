"""从 docs/plankton-views.pdf 的"原始显微图"面板裁出真实样图。

PDF 是课程组整理的论文图版对照（Gong et al., Sensors 2023, CC BY 4.0 等）。
第一页的左边第一列是未标注原图，第 2–4 页左侧是同一视野的原图。
本脚本只做裁剪、缩放和拼contact sheet，不修改 PDF。

用法：
    .venv\\Scripts\\python.exe tools\\extract_samples.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
PDF = ROOT / "docs" / "plankton-views.pdf"
RAW = ROOT / "samples" / "raw"
POSITIVE = ROOT / "samples" / "positives"
PREVIEW = ROOT / "frontend" / "public" / "samples"
MANIFEST = ROOT / "samples" / "manifest.json"
FIGURES = ROOT / "docs" / "figures"


def crop_page1(doc: pymupdf.Document) -> list[Image.Image]:
    """第 1 页：4 行 × 5 列对比图，取第 1 列（原始图像）。"""
    xref = doc[0].get_images(full=True)[0][0]
    pix = pymupdf.Pixmap(doc, xref)
    if pix.n - pix.alpha >= 4:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    width, height = image.size
    left, right = int(width * 0.004), int(width * 0.166)
    top = int(height * 0.032)
    row_height = (height - top) / 4
    crops = []
    for index in range(4):
        box = (
            left,
            int(top + index * row_height) + 4,
            right,
            int(top + (index + 1) * row_height) - 4,
        )
        crops.append(image.crop(box))
    return crops


def crop_pages(doc: pymupdf.Document, page_index: int) -> Image.Image:
    """第 2–4 页：左侧"原始显微图"面板。"""
    page = doc[page_index]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(4, 4))
    page_image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    width, height = page_image.size
    return page_image.crop(
        (int(width * 0.020), int(height * 0.200), int(width * 0.266), int(height * 0.833))
    )


def contact_sheet(crops: list[tuple[str, Image.Image]], out: Path) -> None:
    cell_w, cell_h = 340, 300
    cols = 4
    rows = (len(crops) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + 26)), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 16)
    for index, (label, image) in enumerate(crops):
        thumb = image.copy()
        thumb.thumbnail((cell_w - 8, cell_h - 8))
        x = (index % cols) * cell_w + (cell_w - thumb.width) // 2
        y = (index // cols) * (cell_h + 26) + 22
        sheet.paste(thumb, (x, y))
        draw.text(((index % cols) * cell_w + 8, (index // cols) * (cell_h + 26) + 2), label, fill=(0, 0, 0), font=font)
    sheet.save(out)
    print(f"contact sheet: {out}")


def main() -> int:
    for directory in (RAW, POSITIVE, PREVIEW, FIGURES):
        directory.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(PDF)
    candidates: list[tuple[str, Image.Image]] = []
    for index, image in enumerate(crop_page1(doc)):
        candidates.append((f"P1-{index + 1}", image))
    for page_index in (1, 2, 3):
        candidates.append((f"P{page_index + 1}", crop_pages(doc, page_index)))

    for label, image in candidates:
        path = RAW / f"{label}.png"
        image.save(path, format="PNG")
        print(f"{label}: {image.width}x{image.height} -> {path.relative_to(ROOT)}")
    contact_sheet(candidates, FIGURES / "sample-candidates.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
