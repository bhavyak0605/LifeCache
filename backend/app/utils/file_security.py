"""File validation and safe filename handling for memory ingestion."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re

from PIL import Image
from pypdf import PdfReader


ALLOWED_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".webp": ("image", "image/webp"),
    ".pdf": ("document", "application/pdf"),
    ".txt": ("note", "text/plain"),
    ".wav": ("audio", "audio/wav"),
    ".mp3": ("audio", "audio/mpeg"),
    ".m4a": ("audio", "audio/mp4"),
}


class FileValidationError(ValueError):
    """Raised when an uploaded file fails type, content, or size validation."""


@dataclass(frozen=True)
class ValidatedFileInfo:
    safe_filename: str
    extension: str
    category: str
    mime_type: str
    size_bytes: int


def sanitize_filename(filename: str) -> str:
    """Strip path components and unsafe characters from an uploaded filename."""
    base_name = Path(filename or "memory").name
    stem = Path(base_name).stem
    ext = Path(base_name).suffix.lower()

    clean_stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", stem).strip("._-")
    if not clean_stem:
        clean_stem = "memory"
    clean_stem = clean_stem[:100]
    return f"{clean_stem}{ext}"


def validate_upload_file(filename: str, content: bytes, max_bytes: int) -> ValidatedFileInfo:
    """Validate file extension, size, and internal magic bytes/content."""
    if not filename:
        raise FileValidationError("Filename is required.")

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        supported = ", ".join(sorted(ALLOWED_EXTENSIONS.keys()))
        raise FileValidationError(f"Unsupported file type '{ext}'. Supported types: {supported}")

    size_bytes = len(content)
    if size_bytes == 0:
        raise FileValidationError(f"Uploaded file '{safe_name}' is empty.")
    if size_bytes > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise FileValidationError(
            f"File '{safe_name}' exceeds the maximum allowed size of {max_mb} MB."
        )

    category, mime_type = ALLOWED_EXTENSIONS[ext]
    _verify_content_signature(ext, content, safe_name)

    return ValidatedFileInfo(
        safe_filename=safe_name,
        extension=ext,
        category=category,
        mime_type=mime_type,
        size_bytes=size_bytes,
    )


def _verify_content_signature(ext: str, content: bytes, safe_name: str) -> None:
    """Perform content-level validation to reject spoofed file extensions."""
    if ext in {".jpg", ".jpeg", ".png", ".webp"}:
        try:
            with Image.open(BytesIO(content)) as img:
                img.verify()
        except Exception as exc:
            raise FileValidationError(
                f"File '{safe_name}' is not a valid image: {exc}"
            ) from exc
    elif ext == ".pdf":
        if not content.lstrip().startswith(b"%PDF"):
            raise FileValidationError(f"File '{safe_name}' does not have a valid PDF header.")
        try:
            PdfReader(BytesIO(content))
        except Exception as exc:
            raise FileValidationError(
                f"File '{safe_name}' could not be parsed as a PDF: {exc}"
            ) from exc
    elif ext == ".txt":
        if b"\x00" in content[:4096]:
            raise FileValidationError(f"File '{safe_name}' appears to be binary, not plain text.")
    elif ext == ".wav":
        if len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WAVE":
            raise FileValidationError(f"File '{safe_name}' is not a valid WAV audio file.")
    elif ext == ".mp3":
        if not (
            content[:3] == b"ID3"
            or (len(content) >= 2 and content[0] == 0xFF and (content[1] & 0xE0) == 0xE0)
        ):
            raise FileValidationError(f"File '{safe_name}' does not have a valid MP3 header.")
    elif ext == ".m4a":
        if len(content) < 12 or content[4:8] != b"ftyp":
            raise FileValidationError(f"File '{safe_name}' is not a valid M4A container.")
