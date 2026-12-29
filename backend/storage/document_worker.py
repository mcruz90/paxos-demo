"""Common isolation for inspection and reading of stored synthetic documents."""

import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore

from etl.document_file import DocumentError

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
