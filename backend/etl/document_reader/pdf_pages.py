"""Read PDF pages in file order, including form and free-text appearances."""

import pymupdf

from etl.document_file import pdf_type
from etl.document_reader.join import Hold, Pages
from etl.document_reader.ocr import OCR_LIMIT, scan
from etl.document_reader.visible_text import check_size, check_visible, reject_invisible, render


def large_image(page: pymupdf.Page) -> bool:
    large = False
    for info in page.get_image_info():
        check_size(info["width"], info["height"])
        box = pymupdf.Rect(info["bbox"]) * page.rotation_matrix
        if (box & page.rect).get_area() >= page.rect.get_area() / 4:
            large = True
    return large


def read_pdf(raw: bytes, pages: Pages) -> None:
    pdf_type(raw)
    with pymupdf.open(stream=raw, filetype="pdf") as doc:
        pages.count = doc.page_count
        scans = {page.number for page in doc if large_image(page)}
        if len(scans) > OCR_LIMIT:
            raise Hold("too_many_scanned_pages")
        for page in doc:
            if page.number in scans:
                scan(render(page, 300), pages)
                continue
            reject_invisible(page)
            flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_USE_CID_FOR_UNKNOWN_UNICODE
            text = page.get_text("text", flags=flags, sort=False).removesuffix("\n")
            if not text.strip() and render(page, 100).getextrema()[0] == 255:
                pages.add(b"", "pdf_text")
            elif not text.strip() or "\ufffd" in text:
                scan(render(page, 300), pages)
            else:
                check_visible(page)
                pages.add(text.encode(), "pdf_text")
