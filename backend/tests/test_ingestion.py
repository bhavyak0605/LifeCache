"""Tests for Phase 2 memory ingestion, metadata extraction, validation, and CRUD APIs."""

from fractions import Fraction
from io import BytesIO
from PIL import Image, ImageDraw
import pytest

from app.utils.file_security import sanitize_filename


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (320, 240), color=(40, 110, 140))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "College Tech Event", fill=(255, 255, 255))

    exif = Image.Exif()
    # Make (0x010F), Model (0x0110)
    exif[0x010F] = "Pixel"
    exif[0x0110] = "Pixel 8"
    # ExifIFD (0x8769): DateTimeOriginal (0x9003)
    exif[0x8769] = {0x9003: "2026:02:14 10:30:00"}
    # GPSIFD (0x8825): Mumbai ~ (19.0760 N, 72.8777 E)
    exif[0x8825] = {
        1: "N",
        2: (Fraction(19, 1), Fraction(4, 1), Fraction(3360, 100)),
        3: "E",
        4: (Fraction(72, 1), Fraction(52, 1), Fraction(3972, 100)),
    }

    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_png_screenshot() -> bytes:
    img = Image.new("RGB", (400, 300), color=(245, 247, 250))
    draw = ImageDraw.Draw(img)
    draw.text((20, 30), "Registration Confirmed - Entrepreneurship Summit", fill=(20, 20, 20))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_simple_pdf(text: str) -> bytes:
    """Build a minimal valid single-page PDF containing extractable ASCII text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(out.tell())
        out.write(obj)
    xref_pos = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return out.getvalue()


def test_sanitize_filename_strips_traversal():
    assert sanitize_filename("../../etc/passwd.txt") == "passwd.txt"
    assert sanitize_filename("my event photo (1).JPG") == "my_event_photo_1.jpg"


def test_upload_photo_with_exif_and_gps(test_client):
    jpeg_bytes = _make_jpeg_with_exif()
    resp = test_client.post(
        "/api/memories/upload",
        files=[("files", ("campus_pitch.jpg", jpeg_bytes, "image/jpeg"))],
    )
    assert resp.status_code == 201
    payload = resp.json()
    assert payload["total_files"] == 1
    assert payload["succeeded"] == 1
    assert payload["failed"] == 0

    mem = payload["results"][0]["memory"]
    assert mem["source_type"] == "photo"
    assert mem["processing_status"] == "completed"
    assert mem["captured_at"].startswith("2026-02-14T10:30:00")
    assert mem["latitude"] == pytest.approx(19.076, abs=0.001)
    assert mem["longitude"] == pytest.approx(72.8777, abs=0.001)
    assert mem["metadata"]["camera_model"] == "Pixel 8"

    # Private file retrieval
    file_resp = test_client.get(mem["file_url"])
    assert file_resp.status_code == 200
    assert file_resp.content == jpeg_bytes


def test_upload_screenshot_pdf_txt_and_invalid_batch(test_client):
    png_bytes = _make_png_screenshot()
    pdf_bytes = _make_simple_pdf("Entrepreneurship Summit Schedule 10:00 AM Auditorium")
    txt_bytes = b"Met with Ananya Sharma from Startup Cell after the pitch session."
    bad_jpg = b"not-a-real-jpeg"

    resp = test_client.post(
        "/api/memories/upload",
        files=[
            ("files", ("Screenshot_confirmation.png", png_bytes, "image/png")),
            ("files", ("event_schedule.pdf", pdf_bytes, "application/pdf")),
            ("files", ("meeting_note.txt", txt_bytes, "text/plain")),
            ("files", ("corrupted.jpg", bad_jpg, "image/jpeg")),
        ],
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["total_files"] == 4
    assert data["succeeded"] == 3
    assert data["failed"] == 1

    results = {r["file_name"]: r for r in data["results"]}
    assert results["Screenshot_confirmation.png"]["memory"]["source_type"] == "screenshot"
    assert "Entrepreneurship Summit Schedule" in results["event_schedule.pdf"]["memory"]["extracted_text"]
    assert "Ananya Sharma" in results["meeting_note.txt"]["memory"]["extracted_text"]
    assert results["corrupted.jpg"]["status"] == "failed"
    assert "not a valid image" in results["corrupted.jpg"]["error"]

    # List & Delete
    list_resp = test_client.get("/api/memories")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 3

    target_id = results["meeting_note.txt"]["memory"]["id"]
    reproc_resp = test_client.post(f"/api/memories/{target_id}/reprocess")
    assert reproc_resp.status_code == 200
    assert reproc_resp.json()["processing_status"] == "completed"

    del_resp = test_client.delete(f"/api/memories/{target_id}")
    assert del_resp.status_code == 200

    get_deleted = test_client.get(f"/api/memories/{target_id}")
    assert get_deleted.status_code == 404
