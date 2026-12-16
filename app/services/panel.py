"""Validate and orient evidence before model inference."""
from io import BytesIO
import os

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_api_keys
from app.services.assessment import observations
from app.services.gemini_service import GeminiVisionService

MAX_BYTES = int(os.getenv("ROUNDS_MAX_IMAGE_BYTES", str(16 * 1024 * 1024)))
MAX_PIXELS = int(os.getenv("ROUNDS_MAX_IMAGE_PIXELS", "40000000"))
FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def prepare_image(contents):
    if not contents:
        raise HTTPException(400, "The image is empty")
    if len(contents) > MAX_BYTES:
        raise HTTPException(413, "The image exceeds the upload limit")
    try:
        with Image.open(BytesIO(contents)) as image:
            kind = image.format
            if kind not in FORMATS:
                raise HTTPException(415, "Use a JPEG, PNG or WebP image")
            if image.width * image.height > MAX_PIXELS:
                raise HTTPException(413, "The image exceeds the pixel limit")
            orientation = image.getexif().get(274, 1)
            if orientation == 1:
                image.load()
                return contents, FORMATS[kind], image.width, image.height
            ready = ImageOps.exif_transpose(image)
            ready.load()
            buffer = BytesIO()
            if kind == "JPEG" and ready.mode != "RGB":
                ready = ready.convert("RGB")
            ready.save(buffer, format=kind)
            return buffer.getvalue(), FORMATS[kind], ready.width, ready.height
    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise HTTPException(415, "The photo could not be decoded") from error
    except Image.DecompressionBombError as error:
        raise HTTPException(413, "The image exceeds the pixel limit") from error


def analyze_panel(contents, panel_id):
    data, mime, width, height = prepare_image(contents)
    raw = GeminiVisionService.analyze_label(data, get_api_keys(), mime_type=mime)
    return {"panelId": panel_id, "state": "complete", "width": width, "height": height,
            "model": raw.get("_model"), "observations": observations(raw.get("detections"), panel_id),
            "productName": raw.get("product_name") if isinstance(raw.get("product_name"), str) else None,
            "manufacturer": raw.get("manufacturer") if isinstance(raw.get("manufacturer"), str) else None}
