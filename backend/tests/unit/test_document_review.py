from threading import BoundedSemaphore

import pymupdf
import pytest

from api.document_parts import boundary_for, parse_parts
from etl.document_file import DocumentError, inspect_file


def form(header=b'filename="x"', extra=b""):
    return (
        b'--b\r\nContent-Disposition: form-data; name="file"; '
        + header
        + extra
        + b'\r\n\r\nabc\r\n--b\r\nContent-Disposition: form-data; name="data_origin"'
        + b"\r\n\r\nsynthetic\r\n--b--\r\n"
    )


@pytest.mark.parametrize(
    "body",
    [
        form(extra=b"\r\nbroken"),
        form(extra=b"\r\nContent-Type: multipart/mixed; boundary=y"),
        form(b'filename="../x"'),
        form(b"filename*=UTF-8''..%2Fx"),
        form(b'filename="a\x00b"'),
        form(b'filename="a\x01b"'),
        form(b'filename="\xff"'),
        b"pre" + form(),
        form() + b"post",
    ],
)
def test_reject_bad_forms(body):
    with pytest.raises(DocumentError) as error:
        filename, data, _ = parse_parts(body, b"b")
        inspect_file(filename, data)
    assert error.value.status == 422


def test_missing_and_wrong_boundary():
    with pytest.raises(DocumentError):
        boundary_for("multipart/form-data")
    with pytest.raises(DocumentError):
        parse_parts(form(), b"wrong")


def test_malformed_pdf_native_error(monkeypatch):
    def fail(*args, **kwargs):
        raise pymupdf.mupdf.FzErrorBase(1, "broken")

    monkeypatch.setattr(pymupdf, "open", fail)
    with pytest.raises(DocumentError) as caught:
        inspect_file("x", b"%PDF-broken")
    assert caught.value.status == 422


def test_inspection_timeout(monkeypatch):
    from storage import case_documents

    monkeypatch.setattr(case_documents, "PARSE_SECONDS", 0, raising=False)
    with pytest.raises(DocumentError) as caught:
        case_documents.inspect_bounded("x", b"%PDF-invalid", BoundedSemaphore(2))
    assert caught.value.code == "document_parse_timeout"
    assert caught.value.status == 503
