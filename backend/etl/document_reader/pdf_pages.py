"""Read PDF pages in file order, including form and free-text appearances."""

import pymupdf

from etl.document_file import pdf_type
from etl.document_reader.join import Hold, Pages
from etl.document_reader.visible_text import check_size, check_visible, render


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
        for page in doc:
            if large_image(page):
                raise Hold("unreadable_page")
            text = page.get_text("text", sort=False).removesuffix("\n")
            if not text.strip():
                if render(page, 100).getextrema()[0] < 250:
                    raise Hold("unreadable_page")
            else:
                check_visible(page)
            pages.add(text.encode(), "pdf_text")
