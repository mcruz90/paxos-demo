"""Bounded multipart framing with offsets into one request buffer."""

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
    length = request.headers.get("content-length")
    if length and (not length.isdecimal() or len(length) > 16 or int(length) > BODY_LIMIT):
        raise DocumentError(413, "document_too_large")
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > BODY_LIMIT:
            raise DocumentError(413, "document_too_large")
        buffer.extend(chunk)
    return parse_parts(buffer, boundary)


def part_headers(block: bytes | bytearray) -> Message:
    try:
        headers = HeaderParser(policy=default).parsestr(block.decode("utf-8"))
    except UnicodeDecodeError:
        raise DocumentError(422, "invalid_part_headers") from None
    if (
        headers.defects
        or headers.get_payload()
        or len(headers.get_all("Content-Disposition", [])) != 1
        or headers.get_content_disposition() != "form-data"
        or "Content-Transfer-Encoding" in headers
        or len(headers.get_all("Content-Type", [])) > 1
        or headers.get_content_maintype() == "multipart"
    ):
        raise DocumentError(422, "invalid_part_headers")
    return headers


def part_ranges(body: bytes | bytearray, boundary: bytes) -> tuple[tuple[int, int], ...]:
    marker = b"--" + boundary
    separator = b"\r\n" + marker + b"\r\n"
    suffix = b"\r\n" + marker + b"--"
    end = len(body) - (2 if body.endswith(b"\r\n") else 0)
    if not body.startswith(marker + b"\r\n") or not body.endswith(suffix, 0, end):
        raise DocumentError(422, "invalid_multipart")
    start = len(marker) + 2
    stop = end - len(suffix)
    split = body.find(separator, start, stop)
    second = split + len(separator)
    if split < 0 or body.find(separator, second, stop) >= 0:
        raise DocumentError(422, "invalid_multipart")
    return ((start, split), (second, stop))


def parse_parts(body: bytes | bytearray, boundary: bytes) -> tuple[str, bytes, str]:
    filename = None
    raw = b""
    origin = None
    for start, stop in part_ranges(body, boundary):
        offset = body.find(b"\r\n\r\n", start, min(stop, start + HEADER_LIMIT))
        if offset < 0:
            raise DocumentError(422, "invalid_part_headers")
        headers = part_headers(body[start:offset])
        name = headers.get_param("name", header="content-disposition")
        data = memoryview(body)[offset + 4 : stop]
        if name == "file" and filename is None and headers.get_filename() is not None:
            filename = headers.get_filename()
            raw = bytes(data)
        elif name == "data_origin" and origin is None and data == b"synthetic":
            origin = "synthetic"
        else:
            raise DocumentError(422, "invalid_document_fields")
    if filename is None or origin is None:
        raise DocumentError(422, "missing_document_fields")
    return filename, raw, origin
