"""Common isolation for inspection and reading of stored synthetic documents."""

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore

from etl.document_file import DocumentError
from etl.document_reader.process import bounded_run
from models.document_reading import ReadingResult

READ_SECONDS = 120
OUTPUT_LIMIT = 4_100_000

BACKEND = Path(__file__).resolve().parents[1]


def worker_environment() -> dict[str, str]:
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
    env["PYMUPDF_MESSAGE"] = "fd:2"
    return env


def worker_command(module: str) -> list[str]:
    return [sys.executable, "-B", "-m", module]


@contextmanager
def worker_slot(
    slots: BoundedSemaphore, busy: str, timeout: str, unavailable: str
) -> Iterator[None]:
    if not slots.acquire(blocking=False):
        raise DocumentError(503, busy)
    try:
        yield
    except subprocess.TimeoutExpired:
        raise DocumentError(503, timeout) from None
    except OSError:
        raise DocumentError(503, unavailable) from None
    finally:
        slots.release()


def validate_result(result: ReadingResult) -> ReadingResult:
    if result.status == "held":
        if result.hold_code is None or result.text is not None or result.pages:
            raise ValueError
        return result
    text = result.text
    if result.hold_code or not text or not text.strip() or not result.pages:
        raise ValueError
    if len(result.pages) != result.page_count:
        raise ValueError
    end = 0
    for number, page in enumerate(result.pages, 1):
        start = end + 2 if number > 1 else 0
        if page.number != number or page.start != start or not start <= page.end <= len(text):
            raise ValueError
        if number > 1 and text[end:start] != "\n\n":
            raise ValueError
        if page.method == "ocr" and page.end > start:
            if not result.ocr_version or page.mean_confidence is None:
                raise ValueError
        elif page.mean_confidence is not None:
            raise ValueError
        end = page.end
    if end != len(text):
        raise ValueError
    return result


def read_in_worker(raw: bytes, slots: BoundedSemaphore) -> ReadingResult:
    with worker_slot(
        slots, "document_reading_busy", "document_read_timeout", "document_read_unavailable"
    ):
        code, output = bounded_run(
            worker_command("etl.document_reader"),
            raw,
            READ_SECONDS,
            OUTPUT_LIMIT,
            directory=str(BACKEND),
            environment=worker_environment(),
            tree=True,
        )
        if code == 124:
            raise DocumentError(503, "document_read_timeout")
        if code:
            raise DocumentError(503, "document_read_unavailable")
        try:
            return validate_result(ReadingResult.model_validate_json(output))
        except ValueError:
            raise DocumentError(503, "document_read_unavailable") from None
