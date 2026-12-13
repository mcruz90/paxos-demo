"""Read two bounded form-data parts without spooling document bytes to disk."""

import re
from email.message import Message
from email.parser import HeaderParser
from email.policy import default

from fastapi import Request

from etl.document_file import FILE_LIMIT, DocumentError

HEADER_LIMIT = 8192
BODY_LIMIT = FILE_LIMIT + 2 * HEADER_LIMIT + 1024


def boundary_for(value: str) -> bytes:
    header = Message()
    header["content-type"] = value
    boundary = header.get_boundary() or ""
    if header.get_content_type() != "multipart/form-data" or not re.fullmatch(
        r"[0-9A-Za-z'()+_,./:=? -]{1,70}", boundary
    ):
        raise DocumentError(415, "multipart_required")
    return boundary.encode("ascii")


async def read_parts(request: Request) -> tuple[str, bytes, str]:
    boundary = boundary_for(request.headers.get("content-type", ""))
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > BODY_LIMIT:
            raise DocumentError(413, "document_too_large")
        buffer.extend(chunk)
    return parse_parts(bytes(buffer), boundary)


def parse_parts(body: bytes, boundary: bytes) -> tuple[str, bytes, str]:
    marker = b"--" + boundary
    end = marker + b"--"
    if body.endswith(b"\r\n"):
        body = body[:-2]
    if not body.startswith(marker + b"\r\n") or not body.endswith(b"\r\n" + end):
        raise DocumentError(422, "invalid_multipart")
    middle = body[len(marker) + 2 : -len(end) - 2]
    parts = middle.split(b"\r\n" + marker + b"\r\n", 2)
    filename = None
    raw = b""
    origin = None
    for part in parts:
        offset = part.find(b"\r\n\r\n", 0, HEADER_LIMIT)
        if offset < 0:
            raise DocumentError(422, "invalid_part_headers")
        try:
            headers = HeaderParser(policy=default).parsestr(part[:offset].decode("utf-8"))
        except UnicodeDecodeError:
            raise DocumentError(422, "invalid_part_headers") from None
        if (
            len(headers.get_all("Content-Disposition", [])) != 1
            or headers.get_content_disposition() != "form-data"
            or "Content-Transfer-Encoding" in headers
        ):
            raise DocumentError(422, "invalid_part_headers")
        name = headers.get_param("name", header="content-disposition")
        data = part[offset + 4 :]
        if name == "file" and filename is None and headers.get_filename() is not None:
            filename = headers.get_filename()
            raw = data
        elif name == "data_origin" and origin is None and data == b"synthetic":
            origin = "synthetic"
        else:
            raise DocumentError(422, "invalid_document_fields")
    if filename is None or origin is None:
        raise DocumentError(422, "missing_document_fields")
    return filename, raw, origin
