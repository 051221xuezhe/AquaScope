"""Decode one static upload. Model-specific preprocessing belongs to the predictor."""
from typing import BinaryIO

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

FORMATS = {"PNG", "JPEG", "WEBP", "BMP"}
MIME_TYPES = {"image/png", "image/jpeg", "image/webp", "image/bmp"}
INVALID = "图片为空或已损坏。"
UNSUPPORTED = "只支持单张静态 PNG、JPEG、WebP 或 BMP 图片。"


def decode_image(stream: BinaryIO, content_type: str | None) -> Image.Image:
    header = stream.read(12)
    stream.seek(0)
    if not header:
        raise HTTPException(400, INVALID)
    try:
        with Image.open(stream) as source:
            if source.format not in FORMATS or getattr(source, "n_frames", 1) != 1:
                raise HTTPException(415, UNSUPPORTED)
            # Check size before decoding compressed pixels into memory.
            if source.width * source.height > 24_000_000:
                raise HTTPException(413, "图片超过 2400 万像素。")
            if max(source.size) > 1000 * min(source.size):
                raise HTTPException(400, "图片长宽比过大")
            source.load()
            return ImageOps.exif_transpose(source).convert("RGB")
    except UnidentifiedImageError:
        known = header.startswith((b"\x89PNG", b"\xff\xd8", b"BM")) or header[8:] == b"WEBP"
        if known or content_type in MIME_TYPES:
            raise HTTPException(400, INVALID) from None
        raise HTTPException(415, UNSUPPORTED) from None
    except Image.DecompressionBombError:
        raise HTTPException(413, "图片超过 2400 万像素。") from None
    except (OSError, ValueError, SyntaxError, EOFError):
        raise HTTPException(400, INVALID) from None
