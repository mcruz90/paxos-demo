"""Local file-to-page extraction. Holds never include partial text."""

import pymupdf
from PIL import Image

from etl.denial_letter.file_detector import FileType, detect
from etl.document_file import DocumentError, validate_limits
from etl.document_reader.join import Hold, Pages
from etl.document_reader.pdf_pages import read_pdf
from models.document_reading import ReadingResult


def read_document(raw: bytes) -> ReadingResult:
    pages = Pages()
    try:
        validate_limits("document", raw)
        kind = detect(raw)
        if kind == FileType.text:
            pages.count = 1
            pages.add(raw, "text")
        elif kind == FileType.pdf:
            read_pdf(raw, pages)
        else:
            raise Hold("unreadable_page")
        return pages.finish()
    except Hold as exc:
        return ReadingResult(status="held", hold_code=exc.code, page_count=pages.count)
    except (
        DocumentError,
        ValueError,
        pymupdf.FileDataError,
        pymupdf.mupdf.FzErrorBase,
        Image.DecompressionBombError,
    ):
        return ReadingResult(status="held", hold_code="unreadable_page", page_count=pages.count)
