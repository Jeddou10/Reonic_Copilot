"""Image helpers for vision calls: hash the original, downscale and re-encode before sending.

The cache key uses the hash of the original file plus the downscale settings, never the re-encoded bytes, so a
different Pillow version cannot silently invalidate the cache.
"""
from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps

DEFAULT_LONG_SIDE = 1024
DEFAULT_JPEG_QUALITY = 85


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def downscale_jpeg(path: Path, long_side: int = DEFAULT_LONG_SIDE, quality: int = DEFAULT_JPEG_QUALITY) -> bytes:
    """JPEG bytes with the long side at most `long_side` px. Respects EXIF rotation; never upscales."""
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        scale = long_side / max(im.size)
        if scale < 1:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()


def data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
