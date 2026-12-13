import pymupdf
import pytest

from etl.document_file import DocumentError, inspect_file


def test_text_type_comes_from_bytes():
    assert inspect_file("claim.pdf", b"synthetic input") == "text/plain"


@pytest.mark.parametrize("raw", [b"", b"PK\x03\x04", b"\x00x", b"GIF89a", b"%PDF-broken"])
def test_refuses_invalid_content(raw):
    with pytest.raises(DocumentError):
        inspect_file("claim.txt", raw)


def test_pdf_caps_and_encryption():
    with pymupdf.open() as doc:
        for _ in range(100):
            doc.new_page()
        assert inspect_file("case", doc.tobytes()) == "application/pdf"
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner")
        with pytest.raises(DocumentError):
            inspect_file("case", encrypted)
        doc.new_page()
        with pytest.raises(DocumentError):
            inspect_file("case", doc.tobytes())


def test_byte_limits():
    limit = 10 * 1024**2
    assert inspect_file("x" * 255, b"x" * limit) == "text/plain"
    for name, raw in [("é" * 128, b"x"), ("a/b", b"x"), ("a", b"x" * (limit + 1))]:
        with pytest.raises(DocumentError):
            inspect_file(name, raw)
