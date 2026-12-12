"""Private file storage and short-lived download token helpers."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, status

from app.core.config import settings

MAX_GEOJSON_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ATTACHMENT_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
ALLOWED_GEOJSON_EXTENSIONS = {".geojson", ".json"}
ALLOWED_ATTACHMENT_EXTENSIONS = {
    ".geojson",
    ".json",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
}

ATTACHMENT_MEDIA_TYPES = {
    ".geojson": "application/geo+json",
    ".json": "application/json",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def get_storage_root(override_dir: str | None = None) -> Path:
    """Resolve and ensure the private storage directory exists."""
    root = Path(override_dir or settings.storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_private_bytes(
    *,
    project_id: str,
    subdir: str,
    original_filename: str,
    content: bytes,
    allowed_extensions: set[str],
    max_bytes: int = MAX_GEOJSON_UPLOAD_BYTES,
    storage_dir: str | None = None,
    unsupported_ext_detail: str | None = None,
) -> tuple[str, str, int]:
    """Validate and store project-scoped bytes privately; return (storage_key, sha256, size)."""
    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File content is empty.",
        )
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File exceeds maximum size limit.",
        )

    safe_name = Path(original_filename or "artifact.bin").name
    ext = Path(safe_name).suffix.lower()
    if ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=unsupported_ext_detail or f"Unsupported file extension '{ext or '(none)'}'.",
        )

    checksum = hashlib.sha256(content).hexdigest()
    storage_key = f"projects/{project_id}/{subdir}/{uuid4()}{ext}"
    root = get_storage_root(storage_dir)
    dest = (root / storage_key).resolve()
    if root not in dest.parents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid storage destination path.",
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)
    return storage_key, checksum, len(content)


def save_survey_bytes(
    *,
    project_id: str,
    original_filename: str,
    content: bytes,
    storage_dir: str | None = None,
) -> tuple[str, str, int]:
    """Validate and store an uploaded survey file privately; return (storage_key, sha256, size)."""
    safe_name = Path(original_filename or "survey.geojson").name
    ext = Path(safe_name).suffix.lower()
    return save_private_bytes(
        project_id=project_id,
        subdir="surveys",
        original_filename=original_filename or "survey.geojson",
        content=content,
        allowed_extensions=ALLOWED_GEOJSON_EXTENSIONS,
        max_bytes=MAX_GEOJSON_UPLOAD_BYTES,
        storage_dir=storage_dir,
        unsupported_ext_detail=(
            f"Unsupported file extension '{ext or '(none)'}'. "
            "Phase 2 supports .geojson and .json files; DXF/SHP/KML adapters come later."
        ),
    )


def read_private_bytes(storage_key: str, storage_dir: str | None = None) -> bytes:
    """Safely read stored private bytes after preventing path traversal."""
    root = get_storage_root(storage_dir)
    target = (root / storage_key).resolve()
    if root not in target.parents or not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored file was not found.",
        )
    return target.read_bytes()


def read_survey_bytes(storage_key: str, storage_dir: str | None = None) -> bytes:
    """Safely read stored survey bytes after preventing path traversal."""
    return read_private_bytes(storage_key, storage_dir=storage_dir)


def save_parcel_attachment_bytes(
    *,
    project_id: str,
    original_filename: str,
    content: bytes,
    storage_dir: str | None = None,
) -> tuple[str, str, int, str]:
    """Store a private parcel photo or supporting document; return (key, sha256, size, mime)."""
    safe_name = Path(original_filename or "attachment.bin").name
    ext = Path(safe_name).suffix.lower()
    key, checksum, size = save_private_bytes(
        project_id=project_id,
        subdir="attachments",
        original_filename=safe_name,
        content=content,
        allowed_extensions=ALLOWED_ATTACHMENT_EXTENSIONS,
        max_bytes=MAX_ATTACHMENT_UPLOAD_BYTES,
        storage_dir=storage_dir,
        unsupported_ext_detail=(
            f"Unsupported attachment type '{ext or '(none)'}'. "
            "Supported formats: JPG, PNG, WEBP, PDF, GeoJSON, and JSON."
        ),
    )
    media_type = ATTACHMENT_MEDIA_TYPES.get(ext, "application/octet-stream")
    return key, checksum, size, media_type


def create_short_lived_download_token(
    *, doc_id: str, user_id: str, expires_seconds: int = 300
) -> str:
    """Create a short-lived HMAC-signed download token for private file retrieval."""
    exp = int((datetime.now(UTC) + timedelta(seconds=expires_seconds)).timestamp())
    payload = json.dumps({"doc_id": doc_id, "uid": user_id, "exp": exp}, separators=(",", ":"))
    payload_b64 = base64.urlsafe_b64encode(payload.encode("utf-8")).rstrip(b"=").decode("ascii")
    sig = hmac.new(
        settings.secret_key.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
    return f"{payload_b64}.{sig_b64}"


def verify_short_lived_download_token(token: str) -> tuple[str, str]:
    """Verify a short-lived download token and return (doc_id, user_id)."""
    err = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired file download link.",
    )
    parts = token.split(".")
    if len(parts) != 2:
        raise err
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(
        settings.secret_key.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        pad_sig = sig_b64 + "=" * (-len(sig_b64) % 4)
        actual_sig = base64.urlsafe_b64decode(pad_sig.encode("ascii"))
        if not hmac.compare_digest(actual_sig, expected_sig):
            raise err
        pad_pay = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(pad_pay.encode("ascii")))
    except (ValueError, json.JSONDecodeError) as exc:
        raise err from exc

    exp = payload.get("exp")
    if not isinstance(exp, int) or datetime.now(UTC).timestamp() >= exp:
        raise err
    doc_id = payload.get("doc_id")
    user_id = payload.get("uid")
    if not isinstance(doc_id, str) or not isinstance(user_id, str):
        raise err
    return doc_id, user_id
