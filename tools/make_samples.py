"""生成验收用的占位样图（三来源六张）与八张纯负样本。

正式验收应替换为组长提供的六张预览图：把同名文件放进
``samples/positives``（并在 ``samples/manifest.json`` 更新来源），
或直接覆盖 ``frontend/public/samples`` 下的预览图，再重跑
``scripts/acceptance.ps1`` 即可刷新记录。

本脚本生成的是合成显微图，用于在真实样图到位前验证脚本、接口与页面计数；
不作为模型精度指标。渲染方式接近显微镜视野：照明不均、背景尘埃、
细胞群落由多个小细胞组成，另含少量干扰物。

用法：
    .venv\\Scripts\\python.exe tools\\make_samples.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
POSITIVE_DIR = ROOT / "samples" / "positives"
NEGATIVE_DIR = ROOT / "samples" / "negatives"
PREVIEW_DIR = ROOT / "frontend" / "public" / "samples"
FIXTURE_DIR = ROOT / "frontend" / "e2e" / "fixtures"
MANIFEST = ROOT / "samples" / "manifest.json"

WIDTH, HEIGHT = 640, 480


def smooth_field(rng: np.random.Generator, amp: float) -> np.ndarray:
    """低频照明不均：小网格上采样后双三次放大，避免块状噪声。"""
    small = rng.normal(0.0, 1.0, (3, 4)).astype(np.float32)
    field = Image.fromarray(np.uint8(np.clip(small * 40 + 128, 0, 255)))
    field = field.resize((WIDTH, HEIGHT), Image.BICUBIC).filter(ImageFilter.GaussianBlur(24))
    return (np.asarray(field, dtype=np.float32) - 128.0) / 128.0 * amp


def stamp(
    paint: np.ndarray,
    alpha: np.ndarray,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    color: tuple[float, float, float],
    *,
    opacity: float = 0.9,
    softness: float = 0.35,
    angle: float = 0.0,
) -> None:
    height, width = alpha.shape
    span_x = int(rx * 2.6) + 2
    span_y = int(ry * 2.6) + 2
    x0, x1 = max(0, int(cx) - span_x), min(width, int(cx) + span_x + 1)
    y0, y1 = max(0, int(cy) - span_y), min(height, int(cy) + span_y + 1)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xx - cx, yy - cy
    if angle:
        cos_a, sin_a = np.cos(angle), np.sin(angle)
        dx, dy = dx * cos_a + dy * sin_a, -dx * sin_a + dy * cos_a
    radius = np.sqrt((dx / max(rx, 0.5)) ** 2 + (dy / max(ry, 0.5)) ** 2)
    falloff = np.clip((1.0 - radius) / max(softness, 0.05), 0.0, 1.0) ** 1.25
    weight = falloff * opacity * (1.0 - alpha[y0:y1, x0:x1])
    paint[y0:y1, x0:x1] += np.asarray(color, dtype=np.float32) * weight[..., None]
    alpha[y0:y1, x0:x1] += weight


def add_colony(
    paint: np.ndarray,
    alpha: np.ndarray,
    rng: np.random.Generator,
    cx: float,
    cy: float,
    radius: float,
    cell_color: tuple[float, float, float],
    halo_color: tuple[float, float, float],
) -> int:
    """一个由若干小细胞组成的群落，返回细胞个数（近似真值）。"""
    stamp(paint, alpha, cx, cy, radius * 1.15, radius, halo_color, opacity=0.2, softness=0.9)
    cells = max(6, int(radius * 1.3))
    for _ in range(cells):
        angle = rng.uniform(0, 2 * np.pi)
        distance = np.sqrt(rng.uniform(0, 1)) * radius
        stamp(
            paint,
            alpha,
            cx + np.cos(angle) * distance,
            cy + np.sin(angle) * distance,
            rng.uniform(1.9, 3.6),
            rng.uniform(1.9, 3.6),
            cell_color,
            opacity=rng.uniform(0.55, 0.95),
            softness=0.55,
        )
    return cells


def add_single(
    paint: np.ndarray,
    alpha: np.ndarray,
    rng: np.random.Generator,
    color: tuple[float, float, float],
) -> None:
    rx = rng.uniform(4.5, 9.5)
    stamp(
        paint,
        alpha,
        rng.uniform(20, WIDTH - 20),
        rng.uniform(20, HEIGHT - 20),
        rx,
        rx * rng.uniform(0.75, 1.15),
        color,
        opacity=rng.uniform(0.75, 0.95),
        softness=0.45,
        angle=rng.uniform(0, np.pi),
    )


def add_debris(
    paint: np.ndarray,
    alpha: np.ndarray,
    rng: np.random.Generator,
    count: int,
    color: tuple[float, float, float],
    *,
    radius_range: tuple[float, float] = (1.6, 4.0),
    aspect_range: tuple[float, float] = (0.2, 0.5),
) -> None:
    for _ in range(count):
        rx = rng.uniform(*radius_range)
        stamp(
            paint,
            alpha,
            rng.uniform(20, WIDTH - 20),
            rng.uniform(20, HEIGHT - 20),
            rx,
            rx * rng.uniform(*aspect_range),
            color,
            opacity=rng.uniform(0.45, 0.85),
            softness=0.6,
            angle=rng.uniform(0, np.pi),
        )


def compose(
    paint: np.ndarray,
    alpha: np.ndarray,
    base: tuple[float, float, float],
    rng: np.random.Generator,
    *,
    illumination: float,
    noise: float,
    blur: float,
    vignette: float,
    warm: float = 0.0,
) -> Image.Image:
    field = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    for channel, value in enumerate(base):
        field[..., channel] = value
    field += smooth_field(rng, illumination)[..., None]
    image = paint + field * (1.0 - alpha)[..., None]
    if vignette:
        yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        norm = ((xx / WIDTH - 0.5) ** 2 + (yy / HEIGHT - 0.5) ** 2) / 0.5
        image *= np.clip(1.0 - vignette * norm, 0.25, 1.0)[..., None]
    image += rng.normal(0.0, noise, image.shape)
    if warm:
        image[..., 0] *= 1.0 + warm
        image[..., 2] *= 1.0 - warm
    result = Image.fromarray(np.clip(image, 0, 255).astype(np.uint8))
    if blur > 0:
        result = result.filter(ImageFilter.GaussianBlur(radius=blur))
    return result


def style_settings(style: str) -> dict[str, object]:
    if style == "bright":
        return dict(base=(198.0, 208.0, 200.0), cell=(62.0, 50.0, 42.0), halo=(178.0, 190.0, 178.0),
                    illumination=10.0, noise=2.6, blur=0.6, vignette=0.10, warm=0.0)
    if style == "fluoro":
        return dict(base=(10.0, 13.0, 18.0), cell=(80.0, 232.0, 190.0), halo=(40.0, 120.0, 110.0),
                    illumination=3.0, noise=3.2, blur=0.9, vignette=0.28, warm=0.0)
    return dict(base=(206.0, 196.0, 180.0), cell=(56.0, 48.0, 58.0), halo=(186.0, 178.0, 160.0),
                illumination=14.0, noise=5.0, blur=1.0, vignette=0.35, warm=0.05)


def make_positive(style: str, seed: int, colonies: int, singles: int, debris: int) -> tuple[Image.Image, dict[str, int]]:
    rng = np.random.default_rng(seed)
    config = style_settings(style)
    paint = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    alpha = np.zeros((HEIGHT, WIDTH), dtype=np.float32)
    cells = 0
    for _ in range(colonies):
        cells += add_colony(
            paint, alpha, rng,
            rng.uniform(35, WIDTH - 35), rng.uniform(35, HEIGHT - 35),
            rng.uniform(12, 26), config["cell"], config["halo"],
        )
    for _ in range(singles):
        add_single(paint, alpha, rng, config["cell"])
    add_debris(paint, alpha, rng, debris, (90.0, 84.0, 74.0), radius_range=(5.0, 10.0), aspect_range=(0.16, 0.3))
    image = compose(paint, alpha, config["base"], rng,
                    illumination=config["illumination"], noise=config["noise"],
                    blur=config["blur"], vignette=config["vignette"], warm=config["warm"])
    return image, {"targets": colonies + singles, "cells": cells}


def make_negative(variant: int, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    base = (204.0, 212.0, 206.0) if variant % 3 != 1 else (10.0, 13.0, 18.0)
    paint = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    alpha = np.zeros((HEIGHT, WIDTH), dtype=np.float32)

    if variant == 0:  # 干净空白 + 少量灰尘
        add_debris(paint, alpha, rng, 5, (108.0, 110.0, 100.0), radius_range=(1.5, 3.0))
    elif variant == 1:  # 荧光背景雾 + 热像素
        for _ in range(20):
            x, y = int(rng.integers(0, WIDTH)), int(rng.integers(0, HEIGHT))
            paint[y, x] += np.array([80.0, 190.0, 180.0])
            alpha[y, x] = 1.0
        add_debris(paint, alpha, rng, 3, (90.0, 160.0, 210.0), radius_range=(1.5, 3.0))
    elif variant == 2:  # 纤维/划痕
        for _ in range(3):
            stamp(paint, alpha, rng.uniform(90, WIDTH - 90), rng.uniform(90, HEIGHT - 90),
                  rng.uniform(60, 130), 1.8, (82.0, 78.0, 72.0), opacity=0.7, softness=0.5,
                  angle=rng.uniform(-0.4, 0.4))
    elif variant == 3:  # 气泡边缘
        cx = float(rng.choice([90, WIDTH - 90]))
        cy = float(rng.uniform(140, HEIGHT - 140))
        stamp(paint, alpha, cx, cy, 115.0, 115.0, (150.0, 152.0, 148.0), opacity=0.45, softness=0.07)
        stamp(paint, alpha, cx, cy, 108.0, 108.0, (222.0, 224.0, 218.0), opacity=0.85, softness=0.09)
    elif variant == 4:  # 失焦雾团
        for _ in range(5):
            stamp(paint, alpha, rng.uniform(70, WIDTH - 70), rng.uniform(70, HEIGHT - 70),
                  rng.uniform(35, 80), rng.uniform(35, 80), (30.0, 34.0, 40.0), opacity=0.3, softness=1.0)
    elif variant == 5:  # 灰尘团
        add_debris(paint, alpha, rng, 16, (96.0, 90.0, 82.0), radius_range=(1.4, 3.4))
    elif variant == 6:  # 盖玻片边缘阴影
        paint[:, 0:64] += np.array([118.0, 124.0, 118.0])
        alpha[:, 0:64] = 1.0
        add_debris(paint, alpha, rng, 4, (118.0, 116.0, 108.0))
    else:  # 几乎全空，验证"零目标"成功路径
        pass

    vignette = 0.45 if variant == 5 else 0.18
    blur = 2.2 if variant == 4 else 0.8
    return compose(paint, alpha, base, rng, illumination=12.0, noise=3.6, blur=blur, vignette=vignette)


def main() -> int:
    for directory in (POSITIVE_DIR, NEGATIVE_DIR, PREVIEW_DIR, FIXTURE_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    positives = [
        ("s1-01", "S1 明场·浮游植物涂片", "bright", 101, 24, 12, 5),
        ("s1-02", "S1 明场·浮游植物涂片", "bright", 102, 18, 9, 4),
        ("s2-01", "S2 荧光·核染色", "fluoro", 201, 16, 8, 3),
        ("s2-02", "S2 荧光·核染色", "fluoro", 202, 21, 10, 3),
        ("s3-01", "S3 手机目镜拍摄", "phone", 301, 14, 7, 5),
        ("s3-02", "S3 手机目镜拍摄", "phone", 302, 17, 8, 5),
    ]
    manifest: list[dict[str, object]] = []
    for sample_id, source, style, seed, colonies, singles, debris in positives:
        image, truth = make_positive(style, seed, colonies, singles, debris)
        image.save(POSITIVE_DIR / f"{sample_id}.png", format="PNG", optimize=True)
        image.save(PREVIEW_DIR / f"{sample_id}.png", format="PNG", optimize=True)
        manifest.append(
            {
                "id": sample_id,
                "kind": "positive",
                "source": source,
                "file": f"samples/positives/{sample_id}.png",
                "preview": f"/samples/{sample_id}.png",
                "truth": truth,
                "synthetic": True,
            }
        )

    for index in range(8):
        sample_id = f"n-{index + 1:02d}"
        make_negative(index, 500 + index).save(NEGATIVE_DIR / f"{sample_id}.png", format="PNG", optimize=True)
        manifest.append(
            {
                "id": sample_id,
                "kind": "negative",
                "source": f"负样本变体 {index + 1}",
                "file": f"samples/negatives/{sample_id}.png",
                "truth": {"targets": 0, "debris": 0},
                "synthetic": True,
            }
        )

    import shutil

    shutil.copyfile(POSITIVE_DIR / "s1-01.png", FIXTURE_DIR / "sample-cells.png")
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"生成 {len(positives)} 张样图、8 张负样本；清单：{MANIFEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
