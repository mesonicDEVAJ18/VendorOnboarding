"""OCR for scans and photos with a pinned local Tesseract (issue 11.3).

Images (JPEG, PNG) and PDFs with no text layer are read here. PDF pages are rendered with
pypdfium2 (at most ``OCR_MAX_PAGES``); every page is downscaled to ``OCR_MAX_SIDE`` px on
its long side (Render's free tier has 512 MB) and sent to the ``tesseract`` binary
(LSTM, ``eng``) over stdin, single-threaded, so the same image and the same version give
the same text. The whole file gets ``OCR_TIMEOUT`` seconds. No network, no model download.
"""

import io
import os
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from django.conf import settings

# Where the Windows installer (UB Mannheim) puts it, machine-wide or per user, for local runs
# without PATH set.
WINDOWS_DEFAULTS = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe",
)


class OcrError(Exception):
    """OCR couldn't run or finish; the message is the "not read" reason."""


def command() -> str | None:
    """The tesseract executable, or None when it isn't installed."""
    configured = getattr(settings, "TESSERACT_CMD", "") or "tesseract"
    found = shutil.which(configured)
    if found:
        return found
    if os.name == "nt":
        return next((str(path) for path in WINDOWS_DEFAULTS if path.is_file()), None)
    return None


def available() -> bool:
    return command() is not None


@lru_cache(maxsize=4)
def _version(cmd: str) -> str:
    try:
        out = subprocess.run([cmd, "--version"], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    first = (out.stdout or out.stderr).decode("utf-8", "replace").strip().splitlines()
    return first[0].strip() if first else ""


def version() -> str:
    """e.g. "tesseract 5.3.0" ("" when not installed)."""
    cmd = command()
    return _version(cmd) if cmd else ""


def _downscale(image):
    from PIL import Image  # noqa: PLC0415

    side = settings.OCR_MAX_SIDE
    image = image.convert("L")  # greyscale: smaller, and Tesseract binarises anyway
    if max(image.size) > side:
        image.thumbnail((side, side), Image.Resampling.LANCZOS)
    return image


def pages(data: bytes, fmt: str) -> list:
    """The images to read: the photo itself, or a PDF's first OCR_MAX_PAGES pages rendered."""
    from PIL import Image, UnidentifiedImageError  # noqa: PLC0415

    if fmt == "pdf":
        import pypdfium2 as pdfium  # noqa: PLC0415

        try:
            pdf = pdfium.PdfDocument(data)
        except Exception as exc:  # noqa: BLE001 - pdfium raises PdfiumError and friends
            raise OcrError(f"PDF can't be rendered ({type(exc).__name__})") from exc
        images = []
        try:
            for index in range(min(len(pdf), settings.OCR_MAX_PAGES)):
                page = pdf[index]
                width, height = page.get_size()  # points (1/72 inch)
                scale = min(settings.OCR_MAX_SIDE / max(width, height, 1), 300 / 72)
                images.append(_downscale(page.render(scale=scale).to_pil()))
        finally:
            pdf.close()
        return images
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            return [_downscale(image)]
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise OcrError(f"image can't be opened ({type(exc).__name__})") from exc


def read_text(data: bytes, fmt: str) -> tuple[str, int]:
    """(text, pages read). Raises OcrError with the reason (not installed, timed out, …)."""
    cmd = command()
    if cmd is None:
        raise OcrError("OCR not available (tesseract isn't installed)")
    deadline = time.monotonic() + settings.OCR_TIMEOUT
    images = pages(data, fmt)
    texts = []
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}  # one thread: deterministic and light on memory
    for image in images:
        left = deadline - time.monotonic()
        if left <= 0:
            raise OcrError(f"timed out after {settings.OCR_TIMEOUT} s")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        try:
            out = subprocess.run([cmd, "stdin", "stdout", "-l", "eng", "--oem", "1", "--psm", "3"],
                                 input=buffer.getvalue(), capture_output=True, timeout=left, check=False, env=env)
        except subprocess.TimeoutExpired as exc:
            raise OcrError(f"timed out after {settings.OCR_TIMEOUT} s") from exc
        except OSError as exc:
            raise OcrError(f"tesseract failed to start ({exc.strerror or exc})") from exc
        if out.returncode != 0:
            raise OcrError(f"tesseract failed ({out.stderr.decode('utf-8', 'replace').strip()[:120]})")
        texts.append(out.stdout.decode("utf-8", "replace"))
    return "\n".join(texts), len(images)
