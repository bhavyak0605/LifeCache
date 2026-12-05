"""Metadata, EXIF, GPS, and raw text extraction for supported memory file types."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import re
from typing import Any
import wave

from PIL import ExifTags, Image
from pypdf import PdfReader


_EXIF_TAGS = {v: k for k, v in ExifTags.TAGS.items()}
_GPS_TAGS = ExifTags.GPSTAGS

_SCREENSHOT_HINTS = (
    "screenshot",
    "screen_shot",
    "screencap",
    "capture",
    "confirmation",
    "ticket",
    "receipt",
    "pass",
    "invoice",
    "schedule",
)


@dataclass
class ExtractedMetadata:
    source_type: str
    captured_at: datetime | None = None
    latitude: float | None = None
    longitude: float | None = None
    extracted_text: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def _rational_to_float(val: Any) -> float:
    if isinstance(val, tuple) and len(val) == 2 and val[1] != 0:
        return float(val[0]) / float(val[1])
    return float(val)


def _dms_to_decimal(dms: Any, ref: str | None) -> float | None:
    if not dms or len(dms) != 3:
        return None
    degrees = _rational_to_float(dms[0])
    minutes = _rational_to_float(dms[1])
    seconds = _rational_to_float(dms[2])
    decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
    if ref and str(ref).upper() in {"S", "W"}:
        decimal = -decimal
    return round(decimal, 7)


def _parse_exif_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip().rstrip("\x00")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _parse_pdf_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    # PDF dates often look like D:20250214103000+05'30'
    cleaned = str(value).strip()
    if cleaned.startswith("D:"):
        cleaned = cleaned[2:]
    match = re.match(r"^(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?", cleaned)
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2))
    day = int(match.group(3))
    hour = int(match.group(4) or 0)
    minute = int(match.group(5) or 0)
    second = int(match.group(6) or 0)
    try:
        return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None


def _infer_timestamp_from_filename(filename: str) -> datetime | None:
    patterns = [
        r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})[-_T]?(\d{2})(\d{2})(\d{2})",
        r"(20\d{2})[-_](\d{2})[-_](\d{2})",
        r"(?<!\d)(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)",
    ]
    for pattern in patterns:
        m = re.search(pattern, filename)
        if m:
            groups = [int(g) for g in m.groups()]
            try:
                if len(groups) == 6:
                    return datetime(*groups, tzinfo=timezone.utc)
                return datetime(groups[0], groups[1], groups[2], tzinfo=timezone.utc)
            except ValueError:
                continue
    return None


def extract_file_metadata(
    filename: str,
    category: str,
    mime_type: str,
    content: bytes,
    override_captured_at: datetime | None = None,
    fallback_captured_at: datetime | None = None,
    fallback_latitude: float | None = None,
    fallback_longitude: float | None = None,
    fallback_time_source: str | None = None,
) -> ExtractedMetadata:
    """Extract metadata, timestamps, GPS coordinates, and raw text from file bytes.

    Timestamp priority: explicit user override > EXIF/PDF metadata in the file > device-read
    EXIF ("device_exif") > filename date when it disagrees with the gallery date > gallery
    date ("gallery"). The winning source is recorded in
    ``metadata["timestamp_source"]`` so the assistant never treats a guess as evidence.
    GPS priority: EXIF > device-reported coordinates.
    """
    sha256 = hashlib.sha256(content).hexdigest()
    meta: dict[str, Any] = {"sha256": sha256, "mime_type": mime_type}

    if category == "image":
        result = _extract_image_metadata(filename, content, meta)
    elif category == "document":
        result = _extract_pdf_metadata(filename, content, meta)
    elif category == "note":
        result = _extract_text_metadata(filename, content, meta)
    elif category == "audio":
        result = _extract_audio_metadata(filename, content, meta)
    else:
        result = ExtractedMetadata(source_type="document", metadata=meta)

    embedded_time = result.captured_at
    if override_captured_at is not None:
        result.captured_at = (
            override_captured_at
            if override_captured_at.tzinfo is not None
            else override_captured_at.replace(tzinfo=timezone.utc)
        )
        source = "user_override"
    elif embedded_time is not None:
        source = "exif" if category == "image" else "document_metadata"
    elif fallback_captured_at is not None:
        device_time = (
            fallback_captured_at
            if fallback_captured_at.tzinfo is not None
            else fallback_captured_at.replace(tzinfo=timezone.utc)
        )
        source = fallback_time_source or "device"
        result.captured_at = device_time
        if source == "gallery":
            # The gallery date can be the day a file was copied or saved, not the day it was
            # taken. If the file name carries a different calendar day, trust the file name.
            inferred = _infer_timestamp_from_filename(filename)
            if inferred is not None and inferred.date() != device_time.date():
                result.captured_at = inferred
                source = "filename"
    else:
        inferred = _infer_timestamp_from_filename(filename)
        result.captured_at = inferred
        source = "filename" if inferred is not None else "unknown"
    result.metadata["timestamp_source"] = source

    if (
        result.latitude is None
        and result.longitude is None
        and fallback_latitude is not None
        and fallback_longitude is not None
        and -90.0 <= fallback_latitude <= 90.0
        and -180.0 <= fallback_longitude <= 180.0
    ):
        result.latitude = fallback_latitude
        result.longitude = fallback_longitude
        result.metadata["gps_source"] = "device"
        result.metadata["has_gps"] = True

    return result


def _extract_image_metadata(filename: str, content: bytes, meta: dict[str, Any]) -> ExtractedMetadata:
    lower_name = filename.lower()
    captured_at: datetime | None = None
    lat: float | None = None
    lon: float | None = None
    has_camera_exif = False

    with Image.open(BytesIO(content)) as img:
        meta["width"] = img.width
        meta["height"] = img.height
        meta["image_format"] = img.format

        exif = img.getexif()
        if exif:
            camera_make = exif.get(_EXIF_TAGS.get("Make"))
            camera_model = exif.get(_EXIF_TAGS.get("Model"))
            if camera_make:
                meta["camera_make"] = str(camera_make).strip()
                has_camera_exif = True
            if camera_model:
                meta["camera_model"] = str(camera_model).strip()
                has_camera_exif = True

            # Check primary EXIF and ExifOffset IFD (0x8769)
            exif_ifd = exif.get_ifd(0x8769) if hasattr(exif, "get_ifd") else {}
            dt_raw = (
                (exif_ifd.get(_EXIF_TAGS.get("DateTimeOriginal")) if exif_ifd else None)
                or (exif_ifd.get(_EXIF_TAGS.get("DateTimeDigitized")) if exif_ifd else None)
                or exif.get(_EXIF_TAGS.get("DateTime"))
            )
            captured_at = _parse_exif_datetime(dt_raw)

            # Check GPS IFD (0x8825)
            gps_ifd = exif.get_ifd(0x8825) if hasattr(exif, "get_ifd") else {}
            if gps_ifd:
                gps_parsed = {_GPS_TAGS.get(k, k): v for k, v in gps_ifd.items()}
                lat = _dms_to_decimal(
                    gps_parsed.get("GPSLatitude"),
                    gps_parsed.get("GPSLatitudeRef"),
                )
                lon = _dms_to_decimal(
                    gps_parsed.get("GPSLongitude"),
                    gps_parsed.get("GPSLongitudeRef"),
                )
                if lat is not None and lon is not None:
                    meta["has_gps"] = True

    is_screenshot = any(hint in lower_name for hint in _SCREENSHOT_HINTS) or (
        filename.lower().endswith(".png") and not has_camera_exif
    )
    source_type = "screenshot" if is_screenshot else "photo"

    return ExtractedMetadata(
        source_type=source_type,
        captured_at=captured_at,
        latitude=lat,
        longitude=lon,
        metadata=meta,
    )


def _extract_pdf_metadata(filename: str, content: bytes, meta: dict[str, Any]) -> ExtractedMetadata:
    reader = PdfReader(BytesIO(content))
    pages_text: list[str] = []
    for idx, page in enumerate(reader.pages):
        text = (page.extract_text() or "").strip()
        if text:
            pages_text.append(text)
    extracted_text = "\n\n".join(pages_text).strip() or None

    doc_info = reader.metadata or {}
    meta["page_count"] = len(reader.pages)
    if doc_info.get("/Title"):
        meta["pdf_title"] = str(doc_info.get("/Title"))
    if doc_info.get("/Author"):
        meta["pdf_author"] = str(doc_info.get("/Author"))

    captured_at = _parse_pdf_datetime(doc_info.get("/CreationDate"))
    return ExtractedMetadata(
        source_type="document",
        captured_at=captured_at,
        extracted_text=extracted_text,
        metadata=meta,
    )


def _extract_text_metadata(filename: str, content: bytes, meta: dict[str, Any]) -> ExtractedMetadata:
    decoded: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = content.decode(encoding)
            meta["text_encoding"] = encoding
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        decoded = content.decode("utf-8", errors="replace")

    cleaned = decoded.strip()
    meta["line_count"] = len(cleaned.splitlines()) if cleaned else 0
    meta["char_count"] = len(cleaned)

    return ExtractedMetadata(
        source_type="note",
        extracted_text=cleaned or None,
        metadata=meta,
    )


def _extract_audio_metadata(filename: str, content: bytes, meta: dict[str, Any]) -> ExtractedMetadata:
    if filename.lower().endswith(".wav"):
        try:
            with wave.open(BytesIO(content), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                channels = wf.getnchannels()
                meta["sample_rate"] = rate
                meta["channels"] = channels
                if rate > 0:
                    meta["duration_seconds"] = round(frames / float(rate), 2)
        except Exception:
            pass
    return ExtractedMetadata(
        source_type="audio",
        metadata=meta,
    )
