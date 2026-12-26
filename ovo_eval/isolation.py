"""OS sandbox isolation, run-scoped proxy, process-group cleanup and sealed snapshots (F-EVAL-01).

Default deny. Never falls back to bare-metal execution when isolation is required
and unavailable. Never kills processes by cwd text substring. Never inherits
parent credentials or proxies; gateway credentials stay only inside RunScopedProxy.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

SCHEMA_ISOLATION_RESULT = "ovo.eval-isolation-result/1"
SCHEMA_SNAPSHOT = "ovo.eval-sealed-snapshot/1"
from .proxy import SCHEMA_PROXY_STATS, RunScopedProxy  # re-exported

DEFAULT_PARENT_ENV_ALLOWLIST = (
    "PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TERM",
    "SYSTEMROOT", "WINDIR", "COMSPEC",
)
BACKEND_NAMES = ("macos-seatbelt", "linux-bwrap")

_SECRET_REPLACERS = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"), "[REDACTED]"),
    (re.compile(r"(?i)(api[_-]?key[\"'\s:=]+)[A-Za-z0-9._-]{8,}"), r"\1[REDACTED]"),
]

_BACKEND_CACHE: Optional[Dict[str, Any]] = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _sb_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _resolved(p: Any) -> str:
    return str(Path(p).expanduser().resolve())


def _path_under(child: str, parent: str) -> bool:
    try:
        Path(child).relative_to(parent)
        return True
    except ValueError:
        return False


def default_secret_paths() -> List[str]:
    home = Path.home()
    return [
        str(home / ".ssh"), str(home / ".aws"), str(home / ".gnupg"),
        str(home / ".kimi-code"), str(home / ".codex"), str(home / ".claude"),
        str(home / "Library" / "Keychains"), str(home / "Library" / "Cookies"),
        str(home / "Library" / "Application Support" / "Google"),
        str(home / "Library" / "Application Support" / "Chromium"),
        str(home / ".npmrc"), str(home / ".netrc"), str(home / ".git-credentials"),
    ]


def _user_home_branch_deny_rules(allow_roots: Sequence[str], user_home: Optional[str] = None) -> List[str]:
    """Deny read on every non-allowed branch of user_home without denying shared ancestors.

    Avoids broad (deny subpath user_home) which also blocks execvp() of binaries
    living inside user_home (e.g. venv python). Never traverses into denied dirs.
    """
    import os

    uh = Path(user_home or Path.home()).resolve()
    prefixes = set()
    for r in allow_roots:
        try:
            rr = Path(r).resolve()
        except OSError:
            continue
        cur = rr
        while cur == uh or uh in cur.parents:
            prefixes.add(cur)
            if cur == uh:
                break
            cur = cur.parent

    rules: List[str] = []
    stack = [uh]
    seen = set()
    while stack:
        d = stack.pop()
        if d in seen:
            continue
        seen.add(d)
        try:
            names = sorted(os.listdir(str(d)))
        except OSError:
            continue
        for name in names:
            raw_child = d / name
            child_res = Path(str(raw_child)).resolve()
            if child_res in prefixes or raw_child in prefixes:
                if raw_child.is_dir() and not raw_child.is_symlink():
                    stack.append(child_res)
                continue
            if raw_child.is_symlink():
                rules.append(f'(deny file-read* (literal "{_sb_escape(str(raw_child))}"))')
            else:
                kind = "subpath" if raw_child.is_dir() else "literal"
                rules.append(f'(deny file-read* ({kind} "{_sb_escape(str(raw_child))}"))')
    return rules


def build_seatbelt_profile(
    *,
    workspace: Any,
    home: Any,
    tmp: Any,
    read_allow: Sequence[Any] = (),
    read_deny: Sequence[Any] = (),
    write_allow: Sequence[Any] = (),
    read_only_paths: Sequence[Any] = (),
    secret_deny: Optional[Sequence[Any]] = None,
    network_policy: str = "none",
    proxy_port: Optional[int] = None,
    extra_local_ports: Sequence[int] = (),
    deny_write_roots: Sequence[Any] = (),
) -> str:
    """Default-deny SBPL profile for user files/writes/network, runtime-compatible.

    Starts from allow default for unmediated macOS runtime services (deny default
    breaks dyld/python startup), then explicitly denies all filesystem writes and
    all user-home reads before narrowly re-allowing current run dirs and read-only
    runtime/venv roots; non-allowed branches of user home are denied by explicit rules. Secret paths are denied again at the end.
    """
    ws_r, home_r, tmp_r = _resolved(workspace), _resolved(home), _resolved(tmp)
    user_home = _resolved(Path.home())
    exe_raw = Path(sys.executable).absolute()
    py_roots = {
        _resolved(sys.base_prefix), _resolved(sys.exec_prefix),
        _resolved(sys.prefix), _resolved(exe_raw.parent.parent),
    }
    for anc in [exe_raw.parent] + list(exe_raw.parents):
        if (anc / "pyvenv.cfg").is_file():
            py_roots.add(_resolved(anc))
            break
    import site

    for sp in (site.getsitepackages() if hasattr(site, "getsitepackages") else []):
        if sp and Path(sp).is_dir():
            py_roots.add(_resolved(sp))

    rules = [
        "(version 1)",
        "(allow default)",
        "(deny file-write*)",
        f'(allow file-write* (subpath "{_sb_escape(ws_r)}") (subpath "{_sb_escape(home_r)}") (subpath "{_sb_escape(tmp_r)}"))',
        '(allow file-write* (literal "/dev/null") (literal "/dev/zero"))',
    ]
    forbidden_broad = {"/", user_home, "/private/var", "/var", "/tmp", _resolved("/private/var/folders")}
    for p in read_allow:
        if _resolved(p) in forbidden_broad:
            raise ValueError("read_allow path is too broad for sandbox confinement: %s" % _resolved(p))
    # Compute all explicit read-allow roots first so user-home branch denies never block them.
    all_allow_roots = list(py_roots) + [ws_r, home_r, tmp_r] + [str(x) for x in read_allow]
    rules.extend(_user_home_branch_deny_rules(all_allow_roots, user_home=user_home))
    for d in read_deny:
        rules.append(f'(deny file-read* (subpath "{_sb_escape(_resolved(d))}"))')

    # Re-allow explicit run dirs and read-only runtime/venv roots (later rules win over broad denies).
    for p in sorted(py_roots):
        rules.append(f'(allow file-read* (subpath "{_sb_escape(p)}"))')
        rules.append(f'(allow process-exec (subpath "{_sb_escape(p)}"))')
    exe_lit = str(exe_raw)
    exe_res = str(exe_raw.resolve())
    rules.append(f'(allow file-read* (literal "{_sb_escape(exe_lit)}") (literal "{_sb_escape(exe_res)}"))')
    rules.append(f'(allow process-exec (literal "{_sb_escape(exe_lit)}") (literal "{_sb_escape(exe_res)}"))')
    for p in (ws_r, home_r, tmp_r):
        rules.append(f'(allow file-read* (subpath "{_sb_escape(p)}"))')
    for p in read_allow:
        rp = _resolved(p)
        if Path(rp).is_dir() or Path(rp).exists():
            rules.append(f'(allow file-read* (subpath "{_sb_escape(rp)}"))')
        else:
            rules.append(f'(allow file-read* (literal "{_sb_escape(rp)}"))')
    for p in write_allow:
        rules.append(f'(allow file-read* file-write* (subpath "{_sb_escape(_resolved(p))}"))')

    # Read-only inputs/dependencies must never be written even inside writable workspace.
    for rp in read_only_paths:
        rr = _resolved(rp)
        kind = "subpath" if Path(rr).is_dir() else "literal"
        rules.append(f'(deny file-write* ({kind} "{_sb_escape(rr)}"))')
    for d in deny_write_roots:
        rules.append(f'(deny file-write* (subpath "{_sb_escape(_resolved(d))}"))')

    # Most-specific secret and socket denies last.
    for sp in (secret_deny if secret_deny is not None else default_secret_paths()):
        rules.append(f'(deny file-read* (subpath "{_sb_escape(_resolved(sp))}"))')
    for sock in ("/var/run/docker.sock", "/run/docker.sock", "/var/run/podman/podman.sock"):
        rules.append(f'(deny file-read* file-write* (literal "{sock}"))')

    # Network policy (no inbound listener allowed by default).
    rules.append("(deny network*)")
    if network_policy == "proxy_only" and proxy_port:
        port = int(proxy_port)
        rules.append(f'(allow network-outbound (remote tcp "localhost:{port}"))')
        for ep in extra_local_ports:
            eport = int(ep)
            rules.append(f'(allow network-outbound (remote tcp "localhost:{eport}"))')
    return " ".join(rules) + "\n"


def detect_backend(*, refresh: bool = False) -> Dict[str, Any]:
    """Probe real OS sandbox capability once (never assumes sandbox-exec works)."""
    global _BACKEND_CACHE
    if _BACKEND_CACHE is not None and not refresh:
        return dict(_BACKEND_CACHE)
    info: Dict[str, Any] = {"backend": None, "available": False, "reason": ""}
    if sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").is_file():
        info["backend"] = "macos-seatbelt"
        with tempfile.TemporaryDirectory(prefix="ovo-sb-probe-") as td:
            prof = Path(td) / "probe.sb"
            prof.write_text(build_seatbelt_profile(workspace=td, home=td, tmp=td), encoding="utf-8")
            try:
                p = subprocess.run(["/usr/bin/sandbox-exec", "-f", str(prof), "/usr/bin/true"],
                                   capture_output=True, text=True, timeout=10)
                if p.returncode != 0:
                    info["reason"] = "sandbox-exec preflight failed: " + (p.stderr or "")[:200]
                else:
                    info["available"] = True
            except (OSError, subprocess.TimeoutExpired) as exc:
                info["reason"] = "sandbox-exec preflight error: %s" % exc
    elif sys.platform.startswith("linux") and shutil.which("bwrap"):
        bwrap = shutil.which("bwrap")
        info["backend"] = "linux-bwrap"
        try:
            p = subprocess.run([bwrap, "--unshare-net", "--ro-bind", "/", "/", "--tmpfs", "/tmp", "/usr/bin/true"],
                               capture_output=True, text=True, timeout=10)
            info["available"] = p.returncode == 0
            if not info["available"]:
                info["reason"] = "bwrap preflight failed: " + (p.stderr or "")[:200]
        except (OSError, subprocess.TimeoutExpired) as exc:
            info["reason"] = "bwrap preflight error: %s" % exc
    else:
        info["reason"] = "no supported OS sandbox backend (macOS sandbox-exec or Linux bwrap) found"
    _BACKEND_CACHE = dict(info)
    return info


def build_run_env(
    *,
    run_dir: Path,
    parent_env: Optional[Mapping[str, str]] = None,
    env_overrides: Optional[Mapping[str, str]] = None,
    allowed_parent_keys: Sequence[str] = (),
    proxy_url: str = "",
    trusted_extra_keys: Sequence[str] = (),
) -> Dict[str, str]:
    """Allowlist-only environment with fresh per-run HOME, XDG and TMPDIR.

    Adapter/config-declared keys in env_overrides pass through (with {home}/{tmp}
    placeholders resolved), but overrides cannot escape the isolated home/tmp.
    """
    run_dir = Path(run_dir)
    home = run_dir / "home"
    tmp = run_dir / "tmp"
    xdg_c = home / ".config"
    xdg_ca = home / ".cache"
    xdg_d = home / ".local" / "share"
    for d in (home, tmp, xdg_c, xdg_ca, xdg_d):
        d.mkdir(parents=True, exist_ok=True)
    src_env = os.environ if parent_env is None else parent_env
    allow = list(DEFAULT_PARENT_ENV_ALLOWLIST) + list(allowed_parent_keys)
    env: Dict[str, str] = {}
    for k in allow:
        if k in src_env:
            env[k] = str(src_env[k])
    env.setdefault("PATH", "/usr/bin:/bin")
    env.update({
        "HOME": str(home),
        "TMPDIR": str(tmp),
        "TMP": str(tmp),
        "TEMP": str(tmp),
        "XDG_CONFIG_HOME": str(xdg_c),
        "XDG_CACHE_HOME": str(xdg_ca),
        "XDG_DATA_HOME": str(xdg_d),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "DO_NOT_TRACK": "1",
        "OVO_TELEMETRY": "off",
        "NO_PROXY": "",
        "no_proxy": "",
    })
    protected = {"HOME", "TMPDIR", "TMP", "TEMP", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"}
    for k, v in (env_overrides or {}).items():
        key = str(k)
        val = str(v).replace("{home}", str(home)).replace("{tmp}", str(tmp)).replace("{workspace}", str(run_dir / "workspace"))
        if key in protected:
            if Path(val).resolve() != Path(env[key]).resolve():
                raise ValueError("env_overrides cannot redirect isolated directory %s to %s" % (key, val))
            continue
        env[key] = val
    if proxy_url:
        for pk in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env[pk] = proxy_url
        env["NO_PROXY"] = ""
        env["no_proxy"] = ""
    return env


def redact_text(text: str, extra_secrets: Iterable[str] = ()) -> Tuple[str, int]:
    count = 0
    out = str(text or "")
    for secret in extra_secrets:
        s = str(secret or "")
        if len(s) >= 6 and s in out:
            n = out.count(s)
            out = out.replace(s, "[REDACTED]")
            count += n
    for pattern, repl in _SECRET_REPLACERS:
        out, n = pattern.subn(repl, out)
        count += n
    return out, count


def _pgroup_exists(pgid: int) -> bool:
    try:
        os.killpg(int(pgid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _kill_pgroup(pgid: int, grace_seconds: float = 2.0, proc: Optional[subprocess.Popen] = None) -> bool:
    def sweep_wait(deadline: float) -> None:
        while time.monotonic() < deadline:
            if proc is not None:
                proc.poll()  # reap leader so it does not hold process-group membership as a zombie
            if not _pgroup_exists(pgid):
                return
            time.sleep(0.05)

    try:
        os.killpg(int(pgid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    sweep_wait(time.monotonic() + grace_seconds)
    if _pgroup_exists(pgid):
        try:
            os.killpg(int(pgid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    sweep_wait(time.monotonic() + 2.0)
    if proc is not None:
        try:
            proc.poll()
        except Exception:
            pass
    time.sleep(0.05)
    return not _pgroup_exists(pgid)


def _wrap_linux_bwrap(command: Sequence[str], workspace: str, home: str, tmp: str,
                      proxy_port: Optional[int], network_policy: str) -> List[str]:
    bwrap = shutil.which("bwrap") or "bwrap"
    args = [bwrap, "--die-with-parent", "--new-session"]
    args += ["--unshare-net"] if network_policy != "proxy_only" else []
    args += ["--ro-bind", "/usr", "/usr", "--ro-bind", "/bin", "/bin"]
    if Path("/lib").exists():
        args += ["--ro-bind", "/lib", "/lib"]
    if Path("/lib64").exists():
        args += ["--ro-bind", "/lib64", "/lib64"]
    args += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
             "--bind", tmp, str(tmp), "--bind", home, str(home), "--bind", workspace, str(workspace),
             "--chdir", workspace]
    return args + list(command)


def run_sandboxed_session(
    command: Sequence[str],
    *,
    workspace: Path,
    run_dir: Path,
    env: Mapping[str, str],
    timeout_seconds: float,
    stdout_path: Path,
    stderr_path: Path,
    read_allow: Sequence[Any] = (),
    read_deny: Sequence[Any] = (),
    read_only_paths: Sequence[Any] = (),
    write_allow: Sequence[Any] = (),
    proxy_port: Optional[int] = None,
    extra_local_ports: Sequence[int] = (),
    network_policy: str = "none",
    require_sandbox: bool = True,
    profile_text: Optional[str] = None,
    extra_secret_values: Sequence[str] = (),
    pre_cleanup_seconds: float = 2.0,
) -> Dict[str, Any]:
    """Run one command inside OS sandbox with controlled process group & sealed timing."""
    ws_p, run_p = Path(workspace).resolve(), Path(run_dir).resolve()
    ws_p.mkdir(parents=True, exist_ok=True)
    run_p.mkdir(parents=True, exist_ok=True)
    stdout_path, stderr_path = Path(stdout_path), Path(stderr_path)
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)

    backend_info = detect_backend()
    if require_sandbox and (not backend_info["available"] or backend_info["backend"] not in BACKEND_NAMES):
        return {
            "schema": SCHEMA_ISOLATION_RESULT,
            "status": "BLOCKED",
            "blocked": True,
            "sandbox_backend": backend_info.get("backend"),
            "reason": "BLOCKED: OS sandbox unavailable (%s); bare-metal fallback refused" % (backend_info.get("reason") or "unknown"),
            "exit_code": None, "timed_out": False, "error": "sandbox_unavailable",
            "process_group_cleaned": True, "process_group_alive": False,
            "wall_seconds_monotonic": 0.0, "wall_seconds_clock": 0.0, "clock_drift_seconds": 0.0,
            "cleanup_seconds": 0.0,
        }

    profile_path = run_p / "isolation.sb"
    merged_read_allow = list(read_allow)
    known_ra = [_resolved(x) for x in merged_read_allow]
    user_home_r = _resolved(Path.home())
    for pd in str(env.get("PATH") or "").split(":"):
        if not pd or not Path(pd).is_dir():
            continue
        rp_pd = _resolved(pd)
        if rp_pd in ("/", user_home_r, "/private/var", "/usr", "/var"):
            continue
        candidates = [pd]
        # Only expose parent directory as read root when it is an actual virtualenv root.
        if (Path(pd).parent / "pyvenv.cfg").is_file():
            candidates.append(str(Path(pd).parent))
            for py_name in ("python", "python3"):
                link = Path(pd) / py_name
                if link.exists():
                    real_bin = link.resolve().parent
                    toolchain_root = real_bin.parent
                    if (toolchain_root / "lib").is_dir() and (toolchain_root / "bin").is_dir():
                        candidates.append(str(toolchain_root))
        for cand in candidates:
            if _resolved(cand) not in known_ra:
                merged_read_allow.append(cand)
                known_ra.append(_resolved(cand))
    if profile_text is not None:
        prof = profile_text
    else:
        prof = build_seatbelt_profile(
            workspace=ws_p, home=env.get("HOME") or run_p / "home", tmp=env.get("TMPDIR") or run_p / "tmp",
            read_allow=merged_read_allow, read_deny=read_deny, read_only_paths=read_only_paths,
            write_allow=write_allow,
            network_policy=network_policy, proxy_port=proxy_port, extra_local_ports=extra_local_ports,
            secret_deny=default_secret_paths(),
        )
    profile_path.write_text(prof, encoding="utf-8")

    argv: List[str] = list(command)
    backend = backend_info["backend"]
    if not require_sandbox and (not backend_info["available"] or backend == "linux-bwrap"):
        backend = None
    if backend == "macos-seatbelt":
        argv = ["/usr/bin/sandbox-exec", "-f", str(profile_path)] + argv
    elif backend == "linux-bwrap":
        if network_policy == "proxy_only":
            # Linux bwrap --unshare-net cannot share host loopback without a user-net helper.
            # Refuse proxy_only on bwrap rather than sharing host network unconfined.
            return {
                "schema": SCHEMA_ISOLATION_RESULT, "status": "BLOCKED", "blocked": True,
                "sandbox_backend": backend, "exit_code": None, "timed_out": False,
                "error": "sandbox_unavailable",
                "reason": "BLOCKED: linux-bwrap cannot confine loopback-only proxy access without slirp4netns; refusing bare-metal fallback",
                "process_group_cleaned": True, "process_group_alive": False,
                "wall_seconds_monotonic": 0.0, "wall_seconds_clock": 0.0, "clock_drift_seconds": 0.0,
                "cleanup_seconds": 0.0,
            }
        argv = _wrap_linux_bwrap(command, str(ws_p), env.get("HOME", str(run_p / "home")), env.get("TMPDIR", str(run_p / "tmp")), proxy_port, network_policy)

    t_mono0 = time.monotonic()
    t_wall0 = time.time()
    timed_out = False
    exit_code: Optional[int] = None
    start_error = ""
    cleanup_t0 = time.monotonic()
    with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
        try:
            p = subprocess.Popen(
                argv, cwd=str(ws_p), env=dict(env), stdin=subprocess.DEVNULL,
                stdout=out, stderr=err, start_new_session=True,
            )
        except OSError as exc:
            p = None
            start_error = str(exc)

    if p is not None:
        try:
            p.wait(timeout=float(timeout_seconds))
            exit_code = p.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
        # Always sweep the run's process group after leader exit or timeout to reap background children.
        cleaned = _kill_pgroup(p.pid, grace_seconds=pre_cleanup_seconds, proc=p)
        try:
            p.wait(timeout=2)
        except Exception:
            pass
        cleaned = cleaned and not _pgroup_exists(p.pid)
        exit_code = p.returncode if not timed_out else None
    else:
        cleaned = True

    cleanup_seconds = time.monotonic() - cleanup_t0
    t_mono1 = time.monotonic()
    t_wall1 = time.time()
    mono_s = round(t_mono1 - t_mono0, 4)
    clock_s = round(t_wall1 - t_wall0, 4)
    drift_s = round(clock_s - mono_s, 4)

    # Redact stdout/stderr in place before hashing so secrets never persist in artifacts.
    redactions = 0
    for lp in (stdout_path, stderr_path):
        raw = lp.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        clean, n = redact_text(text, extra_secrets=extra_secret_values)
        redactions += n
        lp.write_text(clean, encoding="utf-8")

    reason = start_error or (
        "session exceeded %ss timeout" % timeout_seconds if timed_out else ""
    )
    return {
        "schema": SCHEMA_ISOLATION_RESULT,
        "status": "BLOCKED" if start_error and "sandbox" in start_error.lower() else ("TIMEOUT" if timed_out else ("COMPLETED" if exit_code == 0 else "ERROR")),
        "blocked": False,
        "sandbox_backend": backend,
        "profile_path": str(profile_path),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "error": reason,
        "process_group_cleaned": bool(cleaned),
        "process_group_alive": _pgroup_exists(p.pid) if p is not None else False,
        "wall_seconds_monotonic": mono_s,
        "wall_seconds_clock": clock_s,
        "clock_drift_seconds": drift_s,
        "environment_invalid": abs(drift_s) > 20.0,
        "sleep_or_suspend_suspected": abs(drift_s) > max(5.0, 0.25 * max(mono_s, 0.01)),
        "cleanup_seconds": round(cleanup_seconds, 4),
        "log_redactions": redactions,
        "finished_at": _utc_now(),
    }


def seal_snapshot(workspace: Path, run_dir: Path, *, snapshot_id: str = "", exclude_prefixes: Sequence[str] = ()) -> Dict[str, Any]:
    """Copy workspace deliverables into a read-only sealed store outside the workspace.

    Refuses symlinks and path escapes. Model process has already exited and its
    process group reaped before this is called; sealed files are chmod 0o444.
    """
    ws = Path(workspace).resolve()
    run_p = Path(run_dir).resolve()
    if not ws.is_dir():
        raise ValueError("workspace does not exist: %s" % ws)
    sid = snapshot_id or ("snap_%s" % hashlib.sha256((_utc_now() + str(ws)).encode()).hexdigest()[:12])
    seal_root = run_p / "sealed"
    target_dir = seal_root / sid
    if target_dir.exists():
        raise ValueError("snapshot already exists (immutable): %s" % target_dir)
    target_files = target_dir / "files"

    entries: List[Tuple[str, Path]] = []
    for p in sorted(ws.rglob("*")):
        rel = str(p.relative_to(ws))
        if any(rel == ex or rel.startswith(ex.rstrip("/") + "/") for ex in exclude_prefixes):
            continue
        if p.is_symlink():
            raise ValueError("sealed snapshot refuses symlinks: %s" % rel)
        if p.is_file() and "__pycache__" not in p.parts:
            resolved = p.resolve()
            if not _path_under(str(resolved), str(ws)):
                raise ValueError("file escapes workspace root: %s" % rel)
            entries.append((rel, p))

    files_map: Dict[str, Dict[str, Any]] = {}
    try:
        for rel, src in entries:
            data = src.read_bytes()
            digest = "sha256:" + hashlib.sha256(data).hexdigest()
            dst = target_files / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            os.chmod(str(dst), 0o444)
            files_map[rel] = {"bytes": len(data), "sha256": digest}
        snap_sha = _canonical_sha256(files_map)
        manifest = {
            "schema": SCHEMA_SNAPSHOT,
            "snapshot_id": sid,
            "snapshot_sha256": "sha256:" + snap_sha,
            "sealed_at": _utc_now(),
            "workspace_source": str(ws),
            "sealed_files_dir": str(target_files),
            "file_count": len(files_map),
            "files": files_map,
        }
        manifest_path = target_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.chmod(str(manifest_path), 0o444)
        return manifest
    except Exception:
        if target_dir.exists():
            for p in target_dir.rglob("*"):
                if p.is_file():
                    try:
                        os.chmod(str(p), 0o644)
                    except OSError:
                        pass
            shutil.rmtree(str(target_dir), ignore_errors=True)
        raise
