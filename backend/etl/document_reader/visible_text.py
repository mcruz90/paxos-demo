"""Check contrast against the final, annotated rendering in page coordinates."""

import pymupdf
from PIL import Image

from etl.document_reader.join import Hold

PIXEL_LIMIT = 25_000_000


def check_size(width: int, height: int) -> None:
    if width <= 0 or height <= 0 or width * height > PIXEL_LIMIT:
        raise Hold("page_too_large")


def render(page: pymupdf.Page, dpi: int) -> Image.Image:
    matrix = pymupdf.Matrix(dpi / 72, dpi / 72)
    box = (page.rect * matrix).irect
    check_size(box.width, box.height)
    pix = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csGRAY, alpha=False)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def reject_invisible(page: pymupdf.Page) -> None:
    if any(span["type"] == 3 or span["opacity"] == 0 for span in page.get_texttrace()):
        raise Hold("hidden_text")


def check_visible(page: pymupdf.Page) -> None:
    words = page.get_text("words", sort=False)
    if not words:
        raise Hold("hidden_text")
    image = render(page, 100)
    matrix = page.rotation_matrix * pymupdf.Matrix(100 / 72, 100 / 72)
    for word in words:
        rect = pymupdf.Rect(word[:4]) * matrix
        if min(rect.width, rect.height) <= 0 or (word[3] - word[1]) * 100 / 72 < 4:
            raise Hold("hidden_text")
        box = rect.irect & pymupdf.IRect(0, 0, *image.size)
        if box.is_empty:
            raise Hold("hidden_text")
        low, high = image.crop(tuple(box)).getextrema()
        if isinstance(high, tuple) or isinstance(low, tuple) or high - low < 16:
            raise Hold("hidden_text")
