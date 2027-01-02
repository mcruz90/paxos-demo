import os
import shutil
import subprocess
from io import BytesIO
from time import monotonic

import pymupdf
import pytest
from PIL import Image

from etl.document_reader import ocr
from etl.document_reader.join import Hold
from etl.document_reader.pipeline import read_document
from etl.document_reader.visible_text import check_size
from tests.unit.test_reader_text import packet_docs


def image_bytes(kind="PNG", count=1):
    buf = BytesIO()
    img = Image.new("L", (60, 60), 255)
    img.paste(0, (0, 0, 30, 30))
    if count > 1:
        img.save(buf, format=kind, save_all=True, append_images=[img] * (count - 1))
    else:
        img.save(buf, format=kind)
    return buf.getvalue()


@pytest.fixture
def engine(monkeypatch):
    calls = []

    def run(args, data, timeout):
        if "--version" in args:
            return b"tesseract 5.4.0\n"
        assert args[1:3] == ["stdin", "stdout"]
        assert "eng" in args and "300" in args and "tsv" in args
        assert 0 < timeout <= 15
        calls.append(Image.open(BytesIO(data)).size)
        return (
            b"level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            b"5\t1\t1\t1\t1\t1\t1\t2\t3\t4\t90\tVisible\n"
            b"5\t1\t1\t1\t1\t2\t1\t2\t3\t4\t70\tscan\x0c\n"
        )

    monkeypatch.setattr(ocr, "run_engine", run)
    return calls


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "TIFF"])
def test_real_image_decoding_with_stub_ocr(kind, engine):
    result = read_document(image_bytes(kind))
    assert result.text == "Visible scan"
    assert engine == [(60, 60)]
    assert result.ocr_version == "5.4.0" and result.pages[0].mean_confidence == 80


def test_tiff_frame_budget(engine):
    result = read_document(image_bytes("TIFF", 20))
    assert len(engine) == len(result.pages) == 20
    assert read_document(image_bytes("TIFF", 21)).hold_code == "too_many_scanned_pages"
    assert len(engine) == 20


def test_mixed_pages_read_picture_at_threshold_and_ignore_scanner_layer(engine):
    with pymupdf.open() as doc:
        doc.new_page().insert_text((20, 40), "First")
        page = doc.new_page(width=144, height=144)
        page.insert_text((20, 25), "Header")
        page.insert_image((0, 72, 72, 144), stream=image_bytes())
        page.insert_text((20, 120), "False", render_mode=3)
        doc.new_page()
        result = read_document(doc.tobytes())
    assert result.text == "First\n\nVisible scan\n\n"
    assert [p.method for p in result.pages] == ["pdf_text", "ocr", "pdf_text"]
    assert [result.text[p.start : p.end] for p in result.pages] == ["First", "Visible scan", ""]
    assert engine == [(600, 600)]


def test_pixel_budget_before_render(engine):
    check_size(5000, 5000)
    with pytest.raises(Hold):
        check_size(5001, 5000)
    with pymupdf.open() as doc:
        page = doc.new_page(width=14400, height=14400)
        page.insert_image(page.rect, stream=image_bytes())
        assert read_document(doc.tobytes()).hold_code == "page_too_large"
    assert not engine


def test_no_words_with_ink_holds(monkeypatch):
    monkeypatch.setattr(ocr, "recognize", lambda image, *args: ("", None, "5.4"))
    assert read_document(image_bytes()).hold_code == "unreadable_page"


def test_engine_timeout_is_transient(monkeypatch):
    def fail(*args):
        raise subprocess.TimeoutExpired("engine", 15)

    monkeypatch.setattr(ocr, "run_engine", fail)
    with pytest.raises(subprocess.TimeoutExpired):
        read_document(image_bytes())


def test_real_scans_and_twenty_page_budget():
    if not shutil.which("tesseract"):
        if os.getenv("REQUIRE_OCR_TESTS") == "1":
            pytest.fail("Tesseract required")
        pytest.skip("No local Tesseract")
    packets, docs = packet_docs("image_only")
    assert len(docs) == 4
    for spec in docs:
        expected = " ".join(spec["pages"][0]).split()
        started = monotonic()
        result = read_document(packets.render_document(spec))
        assert result.status == "read" and result.pages[0].method == "ocr"
        actual = result.text.split()
        errors = word_distance(expected, actual)
        print(spec["doc_id"], monotonic() - started, errors, len(expected))
        assert "SYNTHETIC" in actual and errors < len(expected)
    raw = packets.render_image_only_pdf(docs[0]["pages"] * 20)
    started = monotonic()
    result = read_document(raw)
    assert len(result.pages) == 20 and monotonic() - started < 120


def word_distance(expected, actual):
    row = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        prev, row = row, [i]
        for j, right in enumerate(actual, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + (left != right)))
    return row[-1]


def test_four_scans_reach_full_page_ocr(engine):
    packets, docs = packet_docs("image_only")
    for spec in docs:
        result = read_document(packets.render_document(spec))
        assert result.text == "Visible scan" and result.pages[0].method == "ocr"
    assert len(engine) == 4


def test_version_probe_and_page_share_one_deadline(monkeypatch):
    calls = []
    clock = iter([0, 10, 20])
    monkeypatch.setattr(ocr, "monotonic", lambda: next(clock), raising=False)

    def run(args, data, timeout):
        calls.append(timeout)
        if "--version" in args:
            return b"tesseract 5.4.0\n"
        raise subprocess.TimeoutExpired("engine", timeout)

    monkeypatch.setattr(ocr, "run_engine", run)
    with pytest.raises(subprocess.TimeoutExpired):
        read_document(image_bytes())
    assert calls == [15, 5]


def test_pdf_scan_budget_precedes_engine_launch(engine):
    with pymupdf.open() as doc:
        for _ in range(21):
            page = doc.new_page(width=72, height=72)
            page.insert_image(page.rect, stream=image_bytes())
        assert read_document(doc.tobytes()).hold_code == "too_many_scanned_pages"
    assert not engine


def test_tiff_reports_actual_frame_count_above_pdf_limit(engine):
    result = read_document(image_bytes("TIFF", 101))
    assert result.page_count == 101 and result.hold_code == "too_many_scanned_pages"
    assert not engine


def test_invalid_tsv_is_retryable():
    with pytest.raises(OSError):
        ocr._words(b"level\tconf\ttext\nmalformed\n")
