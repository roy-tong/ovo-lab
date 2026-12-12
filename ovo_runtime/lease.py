"""Cross-process site leases for the shared browser runtime.

The in-process ``SiteLaneLock`` only serializes actions inside one Python
process. Two CLI/MCP processes can still interleave reads and writes on the same
site. A :class:`SiteLease` is a file-backed, expiring lease held for the whole
job, not re-acquired per action.

Portable locking: ``fcntl`` on POSIX and ``msvcrt`` on Windows, with a bounded
wait. A crashed owner leaves an expiring lease; the next caller can reclaim it
after the TTL or immediately when the recorded PID is gone.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

if os.name == "nt":  # pragma: no cover - exercised on Windows CI
    import msvcrt
else:
    import fcntl


class SiteLeaseError(RuntimeError):
    """The site is leased by another live job or this lease is no longer owned."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse(value: Any) -> datetime:
    text = str(value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError("lease timestamps must carry a timezone")
    return parsed.astimezone(timezone.utc)


def _site_key(value: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(str(value or ""))
    host = (parsed.hostname or str(value or "")).strip().lower()
    return host[4:] if host.startswith("www.") else (host or "unknown")


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True
    return True


@contextmanager
def _exclusive(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if os.name == "nt":  # pragma: no cover - exercised on Windows CI
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
            while True:
                try:
                    os.lseek(descriptor, 0, os.SEEK_SET)
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


class SiteLease:
    """One held site lease. Call :meth:`release` when the job ends."""

    def __init__(self, manager: "SiteLeaseManager", path: Path, token: str,
                 site: str, owner: str, task_id: str, expires_at: str) -> None:
        self.manager = manager
        self.path = path
        self.token = token
        self.site = site
        self.owner = owner
        self.task_id = task_id
        self.expires_at = expires_at
        self._released = False

    def record(self) -> Dict[str, Any]:
        return self._read()

    def _read(self) -> Dict[str, Any]:
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SiteLeaseError("site lease is unreadable: %s" % exc) from exc
        if not isinstance(document, dict):
            raise SiteLeaseError("site lease record is not an object")
        return document

    def verify(self, *, now: Optional[datetime] = None) -> "SiteLease":
        if self._released:
            raise SiteLeaseError("site lease for %s was already released" % self.site)
        document = self._read()
        if document.get("token") != self.token:
            raise SiteLeaseError("site lease for %s is owned by another job" % self.site)
        if _parse(document.get("expires_at")) <= (now or _now()):
            raise SiteLeaseError("site lease for %s expired at %s"
                                 % (self.site, document.get("expires_at")))
        if not _pid_alive(int(document.get("pid") or 0)):
            raise SiteLeaseError("site lease owner for %s is no longer running" % self.site)
        return self

    def renew(self, ttl_seconds: Optional[int] = None) -> "SiteLease":
        ttl = self.manager.ttl_seconds if ttl_seconds is None else max(1, int(ttl_seconds))
        with self.manager._guard(self.path):
            document = self._read()
            if document.get("token") != self.token:
                raise SiteLeaseError("site lease for %s is owned by another job" % self.site)
            document["expires_at"] = _iso(_now().replace(microsecond=0)
                                          + _seconds(ttl))
            document["renewed_at"] = _iso(_now())
            self.manager._write(self.path, document)
            self.expires_at = str(document["expires_at"])
        return self

    def release(self) -> None:
        if self._released:
            return
        with self.manager._guard(self.path):
            try:
                document = self._read()
            except SiteLeaseError:
                self._released = True
                return
            if document.get("token") == self.token:
                try:
                    self.path.unlink()
                except FileNotFoundError:
                    pass
        self._released = True

    def __enter__(self) -> "SiteLease":
        self.verify()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.release()


def _seconds(ttl: int):
    from datetime import timedelta

    return timedelta(seconds=ttl)


class SiteLeaseManager:
    """File-backed leases shared by independent CLI and MCP processes."""

    def __init__(self, root: str | Path, *, ttl_seconds: int = 3600,
                 wait_seconds: float = 0.0, poll_seconds: float = 0.25) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = max(1, int(ttl_seconds))
        self.wait_seconds = max(0.0, float(wait_seconds))
        self.poll_seconds = max(0.05, float(poll_seconds))

    def path_for(self, site: str) -> Path:
        key = _site_key(site)
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
        safe = "".join(ch for ch in key if ch.isalnum() or ch in ".-_")[:48] or "site"
        return self.root / ("%s-%s.lease.json" % (safe, digest))

    def _guard(self, path: Path):
        return _exclusive(path.with_suffix(path.suffix + ".guard"))

    @staticmethod
    def _write(path: Path, document: Dict[str, Any]) -> None:
        temporary = path.with_suffix(path.suffix + ".tmp-%s" % uuid.uuid4().hex)
        try:
            with temporary.open("w", encoding="utf-8") as stream:
                json.dump(document, stream, ensure_ascii=False, sort_keys=True, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

    def inspect(self, site: str) -> Optional[Dict[str, Any]]:
        path = self.path_for(site)
        if not path.is_file():
            return None
        with self._guard(path):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None

    def _reclaimable(self, document: Dict[str, Any]) -> bool:
        try:
            expired = _parse(document.get("expires_at")) <= _now()
        except (TypeError, ValueError):
            expired = True
        if expired:
            return True
        return not _pid_alive(int(document.get("pid") or 0))

    def acquire(self, site: str, *, owner: str, task_id: str = "",
                ttl_seconds: Optional[int] = None) -> SiteLease:
        ttl = self.ttl_seconds if ttl_seconds is None else max(1, int(ttl_seconds))
        path = self.path_for(site)
        deadline = time.monotonic() + self.wait_seconds
        last_holder_msg = ""
        while True:
            with self._guard(path):
                busy = False
                if path.is_file():
                    try:
                        document = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        document = {}
                    if document and not self._reclaimable(document):
                        last_holder_msg = (
                            "site %s is leased by %s (job %s) until %s"
                            % (_site_key(site), document.get("owner") or "unknown",
                               document.get("task_id") or "-", document.get("expires_at")))
                        busy = True
                    else:
                        try:
                            path.unlink()
                        except FileNotFoundError:
                            pass
                if not busy:
                    token = uuid.uuid4().hex
                    now = _now().replace(microsecond=0)
                    document = {
                        "schema": "ovo.site-lease/1",
                        "site": _site_key(site),
                        "owner": str(owner),
                        "task_id": str(task_id),
                        "pid": os.getpid(),
                        "token": token,
                        "acquired_at": _iso(now),
                        "expires_at": _iso(now + _seconds(ttl)),
                    }
                    self._write(path, document)
                    return SiteLease(self, path, token, _site_key(site), str(owner),
                                     str(task_id), str(document["expires_at"]))
            if time.monotonic() >= deadline:
                raise SiteLeaseError(last_holder_msg or ("site %s is busy" % _site_key(site)))
            time.sleep(min(self.poll_seconds, max(0.01, deadline - time.monotonic())))


__all__ = ["SiteLease", "SiteLeaseError", "SiteLeaseManager"]
