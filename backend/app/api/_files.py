"""Small helpers shared by the endpoints that take a file."""
from __future__ import annotations

import io
import json
from typing import Optional

from fastapi import HTTPException, UploadFile, status

from backend.app.core.config import Settings


def json_map(text: Optional[str], name: str) -> Optional[dict]:
    if text is None or not text.strip():
        return None
    try:
        value = json.loads(text)
    except ValueError:
        raise HTTPException(422, f"{name} is not valid JSON") from None
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
        raise HTTPException(422, f"{name} must be a JSON object of text to text")
    return value


def file_checked(file: UploadFile, settings: Settings):
    file.file.seek(0, io.SEEK_END)
    size = file.file.tell()
    file.file.seek(0)
    if size > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"The file is larger than {settings.max_upload_mb} MB.")
    if size == 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty.")
    return file.file
