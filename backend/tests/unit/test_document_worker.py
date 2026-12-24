import subprocess
import sys
from threading import BoundedSemaphore

import pymupdf
import pytest

from etl.document_file import DocumentError
from storage import case_documents

PDF = b"%PDF-test"


@pytest.fixture
def slots():
    return BoundedSemaphore(2)


def test_pdf_inspection_from_unrelated_directory(monkeypatch, tmp_path, slots):
    with pymupdf.open() as doc:
        doc.new_page()
        raw = doc.tobytes()
    monkeypatch.chdir(tmp_path)
    assert case_documents.inspect_bounded("x.pdf", raw, slots) == "application/pdf"


@pytest.mark.parametrize(
    ("returncode", "stdout"),
    [
        (1, b"200 application/pdf"),
        (0, b""),
        (0, b"500 unknown"),
        (0, b"200 image/svg+xml"),
        (0, b"422 unknown"),
        (0, b"\xff"),
    ],
)
def test_worker_failure(monkeypatch, returncode, stdout, slots):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args, returncode, stdout),
    )
    with pytest.raises(DocumentError) as error:
        case_documents.inspect_bounded("x.pdf", PDF, slots)
    assert error.value.status == 503


def test_worker_reads_last_line(monkeypatch, slots):
    monkeypatch.setenv("DATABASE_URL", "synthetic-secret")
    monkeypatch.setenv("PYTHONPATH", "untrusted-path")

    def run(*args, **kwargs):
        assert kwargs["env"]["PYMUPDF_MESSAGE"] == "fd:2"
        assert set(kwargs["env"]) <= {"PATH", "SYSTEMROOT", "PYMUPDF_MESSAGE"}
        return subprocess.CompletedProcess(args, 0, b"MuPDF noise\n200 application/pdf\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert case_documents.inspect_bounded("x.pdf", PDF, slots) == "application/pdf"


def test_worker_spawn_failure(monkeypatch, slots):
    def run(*args, **kwargs):
        raise OSError("spawn")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(DocumentError) as error:
        case_documents.inspect_bounded("x.pdf", PDF, slots)
    assert error.value.status == 503


def test_saturation_rejects_without_spawning_another_worker(monkeypatch, slots):
    active = 0

    def run(*args, **kwargs):
        nonlocal active
        active += 1
        try:
            if active == 1:
                assert case_documents.inspect_bounded("x.pdf", PDF, slots) == "application/pdf"
            elif active == 2:
                with pytest.raises(DocumentError) as error:
                    case_documents.inspect_bounded("x.pdf", PDF, slots)
                assert error.value.status == 503
            else:
                pytest.fail("spawned a third inspection worker")
        finally:
            active -= 1
        return subprocess.CompletedProcess(args, 0, b"200 application/pdf")

    monkeypatch.setattr(subprocess, "run", run)
    assert case_documents.inspect_bounded("x.pdf", PDF, slots) == "application/pdf"


def test_timeout_reaps_worker(monkeypatch, slots):
    popen = subprocess.Popen
    children = []

    def launch(args, *positional, **kwargs):
        child = popen([sys.executable, "-c", "import time; time.sleep(60)"], *positional, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(case_documents, "PARSE_SECONDS", 0.1)
    with pytest.raises(DocumentError) as error:
        case_documents.inspect_bounded("x.pdf", PDF, slots)
    assert len(children) == 1
    assert children[0].poll() is not None
    assert error.value.status == 503
