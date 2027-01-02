"""Guards for CVE-2026-137940 (Pillow ImageMath INT32_MIN / -1 crash). See ADR 0028.

The bug is reachable only through an ImageMath divide or modulo. These tests keep
ImageMath out of the backend: a lint ban for first-party code, a runtime check that
the image paths never load the module, and a format allowlist on the OCR path.
"""

import io
import subprocess
import sys
import tomllib
from pathlib import Path

import pytesseract
import pytest
from PIL import Image

from etl.denial_letter.file_detector import FileType
from etl.denial_letter.pipeline import _extract_text_from_bytes

BACKEND = Path(__file__).resolve().parents[2]
INT32_MIN = -(2**31)


def test_ruff_bans_pil_imagemath():
    lint = tomllib.loads((BACKEND / "pyproject.toml").read_text())["tool"]["ruff"]["lint"]
    assert "TID251" in lint["select"]
    banned = lint["flake8-tidy-imports"]["banned-api"]
    assert "CVE-2026-137940" in banned["PIL.ImageMath"]["msg"]


_PROBE = """
import io, sys
from PIL import Image
import pytesseract
from etl.denial_letter.file_detector import FileType
from etl.denial_letter.pipeline import _extract_text_from_bytes
from etl.document_file import inspect_file

img = Image.new("I", (2, 2))
img.putpixel((0, 0), {int32_min})
img.putpixel((1, 0), -1)
raw = io.BytesIO()
img.save(raw, format="TIFF")
pytesseract.image_to_string = lambda image: "SYNTHETIC"
assert inspect_file("letter.tiff", raw.getvalue()) == "image/tiff"
assert _extract_text_from_bytes(raw.getvalue(), FileType.image) == "SYNTHETIC"
from etl.document_reader import ocr
from etl.document_reader.pipeline import read_document
ocr.recognize = lambda image, *args: ("SYNTHETIC", 90, "5.4")
assert read_document(raw.getvalue()).text == "SYNTHETIC"
print("PIL.ImageMath" in sys.modules)
"""


def test_image_paths_never_load_imagemath():
    # A fresh interpreter, so no other test can have loaded the module first.
    probe = _PROBE.format(int32_min=INT32_MIN)
    result = subprocess.run(
        [sys.executable, "-c", probe], cwd=BACKEND, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


@pytest.mark.parametrize("image_format", ["GIF", "BMP"])
def test_ocr_path_rejects_formats_outside_the_allowlist(monkeypatch, image_format):
    monkeypatch.setattr(pytesseract, "image_to_string", lambda image: "SYNTHETIC")
    raw = io.BytesIO()
    Image.new("RGB", (2, 2), color="white").save(raw, format=image_format)
    with pytest.raises(ValueError, match="unsupported image format"):
        _extract_text_from_bytes(raw.getvalue(), FileType.image)
