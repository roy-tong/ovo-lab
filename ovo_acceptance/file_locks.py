"""Portable cross-process file locks and atomic writes for the shared layer.

POSIX uses ``flock``; Windows uses ``msvcrt.locking``. A fixed temporary file
name makes two writers race even when they hold different locks, so the
atomic write keeps a process-unique temporary and publishes with
``os.replace``. The lock waits with a bounded timeout instead of blocking
forever.
"""
from __future__ import annotations

import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

if os.name == "nt":  # pragma: no cover - exercised on Windows CI
    import msvcrt
    fcntl = None  # type: ignore
else:
    msvcrt = None  # type: ignore
    try:  # POSIX; the fallback keeps the module importable elsewhere.
        import fcntl
    except ImportError:  # pragma: no cover - only on non-POSIX platforms
        fcntl = None  # type: ignore

LOCK_TIMEOUT_SECONDS = 60.0


class LockTimeout(RuntimeError):
    """The cross-process lock was not acquired within the timeout."""


def atomic_write(path: Path, text: str) -> None:
    """Write one file atomically with a process-unique temporary name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        "%s.%d.%s.tmp" % (path.name, os.getpid(), uuid.uuid4().hex[:8]))
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(10):
            try:
                os.replace(temporary, path)
                return
            except PermissionError:  # pragma: no cover - Windows sharing window
                if os.name != "nt" or attempt == 9:
                    raise
                time.sleep(0.05)
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:  # pragma: no cover - best-effort cleanup
                pass


@contextmanager
def file_lock(root: Path, timeout: float = LOCK_TIMEOUT_SECONDS) -> Iterator[None]:
    """Exclusive cross-process lock on ``<root>/.lock``."""
    root.mkdir(parents=True, exist_ok=True)
    lock_path = root / ".lock"
    descriptor = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        deadline = time.monotonic() + timeout
        if os.name == "nt" and msvcrt is not None:  # pragma: no cover - Windows CI
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
            while True:
                try:
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise LockTimeout(
                            "timed out waiting for the file lock: %s" % lock_path)
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        elif fcntl is not None:
            while True:
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise LockTimeout(
                            "timed out waiting for the file lock: %s" % lock_path)
                    time.sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        else:  # pragma: no cover - no portable lock available
            yield
    finally:
        os.close(descriptor)


__all__ = ["LockTimeout", "LOCK_TIMEOUT_SECONDS", "atomic_write", "file_lock"]
