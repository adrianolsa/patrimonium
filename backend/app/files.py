import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import get_settings

ALLOWED_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "text/plain": ".txt",
}


def save_upload(upload: UploadFile) -> tuple[str, str, str]:
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    filename = upload.filename or "arquivo"
    suffix = Path(filename).suffix.lower()
    if content_type not in ALLOWED_TYPES and suffix not in {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".txt"}:
        raise HTTPException(status_code=400, detail="Envie um PDF, uma foto ou um texto.")
    if not content_type:
        content_type = "application/octet-stream"
    dest_dir = Path(get_settings().upload_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{suffix or ALLOWED_TYPES.get(content_type, '')}"
    dest = dest_dir / stored_name
    data = upload.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="O arquivo está vazio.")
    dest.write_bytes(data)
    return str(dest), filename, content_type


def save_bytes(data: bytes, filename: str, content_type: str) -> str:
    dest_dir = Path(get_settings().upload_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix.lower()
    dest = dest_dir / f"{uuid.uuid4().hex}{suffix}"
    dest.write_bytes(data)
    return str(dest)
