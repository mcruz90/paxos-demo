import sys
from threading import BoundedSemaphore

import pytest

from etl.document_file import DocumentError
from storage import document_worker as worker


def test_reader_child_protocol_and_separate_slot(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    slots = BoundedSemaphore(1)
    assert worker.read_in_worker(b"synthetic", slots).text == "synthetic"
    with slots, pytest.raises(DocumentError, match="document_reading_busy"):
        worker.read_in_worker(b"x", slots)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "script",
    [
        "print('bad json')",
        "print('x'*10000000)",
        "raise SystemExit(1)",
        'print(\'{"status":"read","page_count":1}\')',
        'print(\'{"status":"held","page_count":1,"text":"secret"}\')',
    ],
)
def test_invalid_or_crashed_child_is_retryable(monkeypatch, script):
    monkeypatch.setattr(worker, "worker_command", lambda _: [sys.executable, "-c", script])
    with pytest.raises(DocumentError) as error:
        worker.read_in_worker(b"x", BoundedSemaphore(1))
    assert error.value.status == 503 and "secret" not in str(error.value)


def test_outer_timeout_stops_ocr_descendant(tmp_path, monkeypatch):
    # A live descendant would keep this local listening socket bound.
    import socket

    marker = tmp_path / "port"
    child = (
        "import socket, time, pathlib; s=socket.socket(); s.bind(('127.0.0.1',0)); "
        "s.listen(); pathlib.Path(" + repr(str(marker)) + ").write_text(str(s.getsockname()[1])); "
        "time.sleep(60)"
    )
    parent = (
        "import subprocess,sys; sys.stdin.buffer.read(); "
        "subprocess.run([sys.executable,'-c'," + repr(child) + "])"
    )
    monkeypatch.setattr(worker, "worker_command", lambda _: [sys.executable, "-c", parent])
    monkeypatch.setattr(worker, "READ_SECONDS", 2)
    with pytest.raises(DocumentError, match="document_read_timeout"):
        worker.read_in_worker(b"x", BoundedSemaphore(1))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", int(marker.read_text())))
