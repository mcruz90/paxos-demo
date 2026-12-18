from io import BytesIO

import httpx
import pytest
from PIL import Image

from api.document_parts import boundary_for, parse_parts
from etl.document_file import DocumentError, inspect_file


def parts(fields):
    req = httpx.Request("PUT", "https://test.invalid", files=fields)
    return parse_parts(req.read(), boundary_for(req.headers["content-type"]))


def test_utf8_filename_and_exact_bytes():
    assert parts([("file", ("é.txt", b"abc\r\n")), ("data_origin", (None, "synthetic"))]) == (
        "é.txt",
        b"abc\r\n",
        "synthetic",
    )


def test_duplicate_part_fails():
    with pytest.raises(DocumentError):
        parts(
            [
                ("file", ("x", b"x")),
                ("data_origin", (None, "synthetic")),
                ("data_origin", (None, "synthetic")),
            ]
        )


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "TIFF"])
def test_image_type_uses_structure(fmt):
    image = BytesIO()
    Image.new("RGB", (1, 1)).save(image, fmt)
    assert inspect_file("x.txt", image.getvalue()) == Image.MIME[fmt]


@pytest.mark.asyncio
async def test_chunked_body_limit_without_content_length(monkeypatch):
    from starlette.requests import Request

    from api import document_parts

    monkeypatch.setattr(document_parts, "BODY_LIMIT", 7)
    chunks = iter([b"1234", b"5678"])

    async def receive():
        return {"type": "http.request", "body": next(chunks), "more_body": True}

    request = Request(
        {"type": "http", "headers": [(b"content-type", b"multipart/form-data; boundary=test")]},
        receive,
    )
    with pytest.raises(DocumentError) as exc:
        await document_parts.read_parts(request)
    assert exc.value.status == 413
