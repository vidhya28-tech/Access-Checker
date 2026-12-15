"""Secure file upload validation and storage helpers."""

from __future__ import annotations

import io
import uuid
from pathlib import Path
from typing import Tuple

from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

ALLOWED_MIME_BY_EXT = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


def validate_and_save_image(
    file_storage: FileStorage,
    upload_dir: Path,
    allowed_extensions: set[str],
    max_size_bytes: int,
) -> Tuple[bool, dict | str]:
    """Validate an uploaded image via extension, byte size, and Pillow verification."""
    if not file_storage or not file_storage.filename:
        return False, "No file selected."

    original_name = secure_filename(file_storage.filename)
    if "." not in original_name:
        return False, "Uploaded file must have an image extension (.jpg, .jpeg, .png, .webp)."

    ext = original_name.rsplit(".", 1)[1].lower()
    if ext not in allowed_extensions or ext not in ALLOWED_MIME_BY_EXT:
        return False, f"Unsupported image extension '.{ext}'. Allowed: jpg, jpeg, png, webp."

    raw_bytes = file_storage.read()
    if not raw_bytes:
        return False, "Uploaded file is empty."

    if len(raw_bytes) > max_size_bytes:
        max_mb = max_size_bytes / (1024 * 1024)
        return False, f"File exceeds maximum allowed size of {max_mb:.1f} MB."

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img_check:
            fmt = (img_check.format or "").lower()
    except (UnidentifiedImageError, Exception):
        return False, "Uploaded file is not a valid image."

    expected_formats = {"jpg": {"jpeg"}, "jpeg": {"jpeg"}, "png": {"png"}, "webp": {"webp"}}
    if fmt not in expected_formats.get(ext, set()):
        return False, "Image file contents do not match its file extension."

    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    target_path = upload_dir / stored_name
    target_path.write_bytes(raw_bytes)

    return True, {
        "file_name": original_name[:255],
        "stored_path": stored_name,
        "mime_type": ALLOWED_MIME_BY_EXT[ext],
        "file_size_bytes": len(raw_bytes),
    }
