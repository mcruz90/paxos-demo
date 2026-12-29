"""English OCR via pipes only. Parse words and confidence from a single TSV run."""

import os
import re
import subprocess
from io import BytesIO
from time import monotonic

from PIL import Image

from etl.document_reader.join import Hold, Pages
from etl.document_reader.process import bounded_run
from etl.document_reader.visible_text import check_size

OCR_LIMIT = 20
OCR_SECONDS = 15
TSV_LIMIT = 16 * 1024**2


def run_engine(args: list[str], data: bytes, timeout: float) -> bytes:
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
    env["OMP_THREAD_LIMIT"] = "1"
    code, output = bounded_run(args, data, timeout, TSV_LIMIT, environment=env)
    if code:
        raise OSError("ocr_failed")
    return output


def _words(tsv: bytes) -> tuple[str, float | None]:
    lines: list[str] = []
    scores: list[float] = []
    last = None
    try:
        rows = tsv.decode("utf-8").split("\n")
        if not rows[0].rstrip().endswith("conf\ttext"):
            raise ValueError
        for row in rows[1:]:
            if not row.strip():
                continue
            cols = row.split("\t", 11)
            if len(cols) != 12 or cols[0] not in {"1", "2", "3", "4", "5"}:
                raise ValueError
            if cols[0] != "5":
                continue
            word = cols[11].strip()
            if not word:
                continue
            key = cols[1:5]
            if key != last:
                lines.append(word)
                last = key
            else:
                lines[-1] += " " + word
            score = float(cols[10])
            if not 0 <= score <= 100:
                raise ValueError
            scores.append(score)
    except (ValueError, IndexError):
        raise OSError("invalid_ocr_output") from None
    return "\n".join(lines), sum(scores) / len(scores) if scores else None


def _version() -> str:
    version = run_engine(["tesseract", "--version"], b"", OCR_SECONDS)
    match = re.match(rb"tesseract ([0-9][0-9a-zA-Z.+_-]{0,63})\s", version)
    if not match:
        raise OSError("unknown_ocr_version")
    return match[1].decode("ascii")


def recognize(image: Image.Image, version: str | None) -> tuple[str, float | None, str]:
    deadline = monotonic() + OCR_SECONDS
    version = version or _version()
    buf = BytesIO()
    image.save(buf, format="PNG")
    args = ["tesseract", "stdin", "stdout", "-l", "eng", "--dpi", "300", "tsv"]
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise subprocess.TimeoutExpired("tesseract", OCR_SECONDS)
    text, confidence = _words(run_engine(args, buf.getvalue(), remaining))
    return text, confidence, version


def scan(image: Image.Image, pages: Pages) -> None:
    pages.scans += 1
    if pages.scans > OCR_LIMIT:
        raise Hold("too_many_scanned_pages")
    if image.getextrema()[0] == 255:
        pages.add(b"", "ocr")
        return
    text, confidence, pages.version = recognize(image, pages.version)
    if not text.strip():
        raise Hold("unreadable_page")
    pages.add(text.encode(), "ocr", confidence)


def read_images(raw: bytes, pages: Pages) -> None:
    try:
        with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "TIFF"]) as image:
            count = getattr(image, "n_frames", 1) if image.format == "TIFF" else 1
            pages.count = count
            if count > OCR_LIMIT:
                raise Hold("too_many_scanned_pages")
            for frame in range(count):
                image.seek(frame)
                check_size(*image.size)
                visible = image.convert("RGBA")
                white = Image.new("L", image.size, 255)
                white.paste(visible.convert("L"), mask=visible.getchannel("A"))
                scan(white, pages)
    except (EOFError, SyntaxError, Image.UnidentifiedImageError):
        raise Hold("unreadable_page") from None
