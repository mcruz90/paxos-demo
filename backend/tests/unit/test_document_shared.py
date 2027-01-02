import pytest

from etl import case_intake, text_rules
from storage.document_worker import worker_environment


def test_canonical_text_shared_with_independent_limits():
    raw = "Ａ\r\nB\u200b".encode()
    assert text_rules.canonical_text(raw, 20) == case_intake._canonical_text(raw) == "A\nB"
    with pytest.raises(case_intake.IntakeHeld, match="document_too_large"):
        text_rules.canonical_text(raw, 2)
    with pytest.raises(case_intake.IntakeHeld, match="unsupported_document"):
        text_rules.canonical_text(b"abc\f", 20)


def test_worker_environment_excludes_credentials(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "secret")
    assert set(worker_environment()) <= {"PATH", "SYSTEMROOT", "PYMUPDF_MESSAGE"}
    assert worker_environment()["PYMUPDF_MESSAGE"] == "fd:2"
