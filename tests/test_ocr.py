"""Issue 11.3: scans and photos are read with a local Tesseract. Skipped where it isn't installed."""

import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from onboarding import intake, pipeline, samples
from onboarding.models import CheckResult, DocumentReading, Outcome, Submission
from onboarding.reader import ocr
from onboarding.reader import read as reader

pytestmark = pytest.mark.skipif(not ocr.available(), reason="tesseract isn't installed")


def scan(lines, *, angle=0.0, size=(1240, 1754)) -> Image.Image:
    """An A4 page at 150 dpi with ``lines`` printed on it, optionally turned by ``angle`` degrees."""
    page = Image.new("L", size, 255)
    draw = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=34)
    for index, line in enumerate(lines):
        draw.text((90, 120 + index * 58), line, fill=0, font=font)
    if angle:
        page = page.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    return page


def encoded(image: Image.Image, fmt: str) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB" if fmt in ("JPEG", "PDF") else "L").save(buffer, format=fmt)
    return buffer.getvalue()


PAN_LINES = samples.document_lines("PAN", samples.india_company())


def test_clean_scan_png_is_read():
    reading = reader.read(encoded(scan(PAN_LINES), "PNG"))
    assert reading.is_read and reading.source == reader.OCR
    assert reading.engine.startswith("tesseract")
    assert "PAN:AAACA1234F" in reading.identifiers


def test_skewed_phone_photo_jpeg_is_read():
    reading = reader.read(encoded(scan(PAN_LINES, angle=4), "JPEG"))
    assert reading.is_read and "PAN:AAACA1234F" in reading.identifiers


def test_scanned_pdf_without_a_text_layer_is_read_by_ocr():
    lines = samples.document_lines("BANK", samples.india_company())
    reading = reader.read(encoded(scan(lines), "PDF"))
    assert reading.source == reader.OCR and reading.pages == 1
    assert "IFSC:HDFC0001234" in reading.identifiers


def test_blank_page_is_not_read_with_the_reason():
    reading = reader.read(encoded(scan([]), "PNG"))
    assert reading.status == reader.NOT_READ and "no legible text" in reading.reason


def test_large_photo_is_downscaled_first():
    image = scan(PAN_LINES, size=(4000, 5600))
    assert max(ocr._downscale(image).size) == 2000


def test_timeout_is_not_read_never_a_failure(settings, monkeypatch):
    def too_slow(*args, **kwargs):
        import subprocess
        raise subprocess.TimeoutExpired(args[0], 1)

    monkeypatch.setattr("onboarding.reader.ocr.subprocess.run", too_slow)
    monkeypatch.setattr("onboarding.reader.ocr.version", lambda: "tesseract test")
    reading = reader.read(encoded(scan(PAN_LINES), "PNG"))
    assert reading.status == reader.NOT_READ and "timed out after 20 s" in reading.reason


def test_photographed_documents_reach_the_checks(vendor, fake_gmail):
    values = {**samples.india_company(), "contact_email": vendor.invited_email}
    pipeline.new_version(vendor, kind=Submission.Kind.INITIAL, values=values, actor="vendor")
    files = samples.document_files(samples.india_company(), ["GST_a.pdf", "BANK_a.pdf"])
    files["PAN_photo.jpg"] = encoded(scan(PAN_LINES, angle=3), "JPEG")
    fake_gmail.deliver(sender=vendor.invited_email, subject=f"Re: {vendor.reference}", attachments=files)
    intake.poll(throttle=False)
    reading = DocumentReading.objects.get(document__filename="PAN_photo.jpg")
    assert reading.source == "ocr" and reading.engine.startswith("tesseract")
    check = CheckResult.objects.get(submission__vendor=vendor, code="DOC_IDS_MATCH")
    assert check.outcome == Outcome.PASS, check.internal_note
    assert ("PAN card · PAN", "match") in [(r["label"], r["result"]) for r in check.evidence["matches"]]
