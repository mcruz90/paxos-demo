"""Inspect synthetic file structure without rendering pages or extracting text."""

import re
import unicodedata
from io import BytesIO

import pymupdf
from PIL import Image

from etl.denial_letter.file_detector import FileType, detect

FILE_LIMIT = 10 * 1024**2
CASE_LIMIT = 50 * 1024**2
PAGE_LIMIT = 100
FILENAME_LIMIT = 255


class DocumentError(ValueError):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def pdf_type(raw: bytes) -> str:
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            if doc.needs_pass or doc.xref_get_key(-1, "Encrypt")[0] != "null":
                raise DocumentError(422, "encrypted_pdf")
            if doc.is_repaired or not 1 <= doc.page_count <= PAGE_LIMIT:
                raise DocumentError(422, "invalid_pdf_or_page_count")
    except (RuntimeError, pymupdf.FileDataError, pymupdf.mupdf.FzErrorBase):
        raise DocumentError(422, "invalid_pdf") from None
    return "application/pdf"


def image_type(raw: bytes) -> str:
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "TIFF"]) as img:
            if img.format is None:
                raise ValueError()
            media = Image.MIME[img.format]
            img.verify()
            return media
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise DocumentError(415, "unsupported_document_type") from None


def validate_limits(filename: str, raw: bytes) -> None:
    if (
        not filename
        or len(filename.encode()) > FILENAME_LIMIT
        or any(c in "/\\" or unicodedata.category(c).startswith("C") for c in filename)
    ):
        raise DocumentError(422, "invalid_filename")
    if len(raw) > FILE_LIMIT:
        raise DocumentError(413, "document_too_large")
    if not raw:
        raise DocumentError(422, "empty_document")


def inspect_file(filename: str, raw: bytes) -> str:
    validate_limits(filename, raw)
    try:
        kind = detect(raw)
        if kind == FileType.text:
            raw.decode("utf-8")
            if re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", raw):
                raise ValueError()
            return "text/plain"
    except ValueError:
        raise DocumentError(415, "unsupported_document_type") from None
    return pdf_type(raw) if kind == FileType.pdf else image_type(raw)
