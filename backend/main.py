"""Local single-image inference and audited data index."""
import csv
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError


@asynccontextmanager
async def lifespan(app):
    app.state.model = None
    try:
        from .cascade import Cascade
        app.state.model = Cascade()
    except Exception:
        logging.exception("无法加载 joint-07/11/13，请检查本地推理依赖和权重")
    try:
        yield
    finally:
        app.state.model = None


app = FastAPI(title="AquaScope", version="0.2.0", lifespan=lifespan)
app.state.model = None
inference_lock = Lock()
FORMATS = {"PNG", "JPEG", "WEBP", "BMP"}

MANIFEST = Path(__file__).resolve().parents[1] / "data/manifests/FMPD-field-audit.csv"


@app.get("/api/health")
def health():
    model = app.state.model
    return {"name": app.title, "status": "ok", "model_loaded": model is not None,
            "device": model.device if model else None,
            "models": ["joint-07-p2", "joint-13-bloom", "joint-11-mined"] if model else []}


@app.post("/api/predict")
def predict(file: UploadFile):
    """上传单张 PNG、JPEG、WebP 或 BMP。返回原图坐标、目标数和复核结果。"""
    if file.size is not None and file.size > 32 * 1024 * 1024:
        raise HTTPException(413, "图片文件不能超过 32 MiB")
    with inference_lock:
        try:
            with Image.open(file.file) as src:
                if src.format not in FORMATS or getattr(src, "is_animated", False):
                    raise HTTPException(415, "仅支持单张 PNG、JPEG、WebP 或 BMP")
                if src.width * src.height > 24_000_000:
                    raise HTTPException(413, "图片不能超过 2400 万像素")
                if max(src.size) > 1000 * min(src.size):
                    raise HTTPException(400, "图片长宽比过大")
                image = ImageOps.exif_transpose(src).convert("RGB")
        except Image.DecompressionBombError as exc:
            raise HTTPException(413, "图片尺寸过大") from exc
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
            raise HTTPException(400, "图片损坏或无法解码") from exc
        model = app.state.model
        if model is None:
            raise HTTPException(503, "检测模型未就绪，请检查服务启动日志")
        return model.predict(image)


@app.get("/api/datasets/fmpd")
def summary():
    with MANIFEST.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return {
        "source": "FMPD",
        "scope": "annotation_index",
        "images": len(rows),
        "candidate_images": sum(int(row["eligible"]) for row in rows),
        "target_boxes": sum(int(row["phytoplankton_boxes"]) for row in rows),
        "non_target_boxes": sum(int(row["non_target_boxes"]) for row in rows),
    }
