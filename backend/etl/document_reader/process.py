"""Bound pipe traffic and terminate the document process tree on every exit."""

import os
import signal
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from time import monotonic
from typing import IO


def _windows_job(pid: int) -> Callable[[], None]:
    # The reader cannot launch OCR before we assign the job and send the input.
    if sys.platform != "win32":
        raise OSError("windows_only")
    import ctypes
    from ctypes.wintypes import HANDLE

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = HANDLE
    kernel.OpenProcess.restype = HANDLE
    job = HANDLE(kernel.CreateJobObjectW(None, None))
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    process = HANDLE(kernel.OpenProcess(0x0101, False, pid))  # SET_QUOTA | TERMINATE
    try:
        if not process or not kernel.AssignProcessToJobObject(job, process):
            error = ctypes.get_last_error()
            kernel.CloseHandle(job)
            raise ctypes.WinError(error)
    finally:
        if process:
            kernel.CloseHandle(process)

    def stop() -> None:
        try:
            if not kernel.TerminateJobObject(job, 1):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel.CloseHandle(job)

    return stop


def _kill_group(pid: int) -> None:
    if sys.platform == "win32":
        raise OSError("posix_only")
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # Clean exit with no remaining descendants.


def _send(pipe: IO[bytes], raw: bytes) -> None:
    with pipe:
        pipe.write(raw)


def bounded_run(
    command: list[str],
    raw: bytes,
    timeout: float,
    limit: int,
    *,
    environment: dict[str, str],
    directory: str | None = None,
    tree: bool = False,
) -> tuple[int, bytes]:
    deadline = monotonic() + timeout
    with (
        subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=directory,
            env=environment,
            start_new_session=tree and os.name != "nt",
        ) as proc,
        ThreadPoolExecutor(2) as pool,
    ):
        assert proc.stdin and proc.stdout
        stop: Callable[[], None] = proc.kill
        try:
            if tree:
                if os.name == "nt":
                    stop = _windows_job(proc.pid)
                else:
                    stop = partial(_kill_group, proc.pid)
            sent = pool.submit(_send, proc.stdin, raw)
            received = pool.submit(proc.stdout.read, limit + 1)
            output = received.result(timeout=deadline - monotonic())
            if len(output) > limit:
                raise OSError("worker_output_limit")
            code = proc.wait(timeout=deadline - monotonic())
            if not code:
                sent.result(timeout=deadline - monotonic())
            return code, output
        except TimeoutError:
            raise subprocess.TimeoutExpired(command, timeout) from None
        finally:
            stop()
