#!/usr/bin/env python3
"""Build wheels and verify clean, dependency-complete installs for every product.

Three separate checks, because they answer different questions:

1. Standalone install — one product in a fresh venv, with real dependency
   resolution and a blocking ``pip check``.
2. Family install — all registered products together, one authoritative ``ovo-lab``
   distribution, correct module ownership and no duplicate console scripts.
3. Runtime integration — import the installed modules and run the declared
   entry points, not just ``--version``.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAMILY = Path(os.environ.get("OVO_FAMILY_ROOT") or (ROOT if (ROOT / "Askovo").is_dir() else ROOT.parent)).absolute()

def _verovo_repo_root() -> Path:
    candidate = Path(os.environ.get("VEROVO_HOME") or (FAMILY / "Verovo/代码仓库"))
    if (candidate / "pyproject.toml").is_file() and (candidate / "healthcheck").is_dir() and (candidate / "buyer-ledger").is_dir():
        return candidate
    for parent in (candidate.parent, candidate.parent.parent):
        if (parent / "pyproject.toml").is_file() and (parent / "healthcheck").is_dir():
            return parent
    return candidate


PRODUCTS = (
    ("askovo", Path(os.environ.get("ASKKOVO_HOME") or (FAMILY / "Askovo")),
     "askovo", "askovo", ["askovo", "--version"]),
    ("folovo", Path(os.environ.get("FOLOVO_HOME") or (FAMILY / "Folovo")),
     "folovo", "folovo", ["folovo", "--version"]),
    ("verovo", _verovo_repo_root(),
     "verovo", "verovo_healthcheck", ["verovo", "--version"]),
    ("verovo-buyer-ledger", Path(os.environ.get("VEROVO_LEDGER_HOME")
                                 or (FAMILY / "Verovo/代码仓库/buyer-ledger")),
     "verovo-buyer-ledger", "buyer_ledger", ["verovo-ledger", "--help"]),
    ("growovo", Path(os.environ.get("GROWOVO_HOME")
                     or (FAMILY / "Growovo/代码仓库/Growovo")),
     "growovo", "core", ["mkt", "--help"]),
    ("uep", Path(os.environ.get("VIDOVO_HOME") or (FAMILY / "Vidovo")) / "uep",
     "uep", "uep", ["uep", "--help"]),
    ("vidovo", Path(os.environ.get("VIDOVO_HOME") or (FAMILY / "Vidovo")) / "360-agent",
     "vidovo", "agent360", ["vidovo", "version"]),
    ("resovo", Path(os.environ.get("RESOVO_HOME") or (FAMILY / "Resovo")),
     "resovo", "resovo", ["resovo", "--version"]),
    ("adovo", Path(os.environ.get("ADOVO_HOME") or (FAMILY / "Adovo")),
     "adovo", "adovo", ["adovo", "--version"]),
)

SHARED_IMPORTS = ("ovo_acceptance", "ovo_content", "ovo_eval", "ovo_runtime", "ovo_telemetry")
OWNERSHIP = {
    "ovo_acceptance": {"ovo-lab"},
    "ovo_content": {"ovo-lab"},
    "ovo_eval": {"ovo-lab"},
    "ovo_runtime": {"ovo-lab"},
    "ovo_telemetry": {"ovo-lab"},
    "buyer_ledger": {"verovo"},
    "agent360": {"vidovo"},
    "uep": {"uep"},
    "adovo": {"adovo"},
    "resovo": {"resovo"},
}


def run(argv, cwd=None, timeout=300, env=None):
    merged = dict(os.environ)
    merged.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    merged.update(env or {})
    return subprocess.run([str(item) for item in argv], cwd=str(cwd) if cwd else None,
                          text=True, capture_output=True, timeout=timeout, env=merged)


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _venv_pip(venv: Path) -> Path:
    return venv / ("Scripts/pip.exe" if os.name == "nt" else "bin/pip")


def _script(venv: Path, name: str) -> Path:
    return venv / ("Scripts/%s.exe" % name if os.name == "nt" else "bin/%s" % name)


def _python_json(python: Path, code: str, cwd: Path):
    return run([python, "-c", code], cwd=cwd)


def _install_args(offline: bool, wheelhouse: Path, shared: bool = False, allow_missing: bool = False,
                  extra_find_links=()):
    args = ["--find-links", str(wheelhouse)]
    for extra in (extra_find_links or ()):
        args.extend(["--find-links", str(extra)])
    if offline:
        args.append("--no-index")
        if allow_missing:
            args.append("--no-deps")
    return args


def _check_pip(pip: Path, *, allow_missing: bool, work: Path):
    done = run([pip, "check"], cwd=work, timeout=120)
    detail = ((done.stdout or "") + (done.stderr or "")).strip()
    if done.returncode == 0:
        return {"status": "ok", "detail": "pip check: no broken requirements"}
    if allow_missing:
        return {"status": "ok", "dependency_check": "missing", "detail": detail[-1200:]}
    return {"status": "missing_dependencies", "detail": detail[-1600:]}


def _build_shared(wheelhouse: Path, results, offline: bool = False):
    extra = ["--no-isolation"] if offline else []
    benv = {"PIP_NO_INDEX": "1", "PIP_NO_BUILD_ISOLATION": "1"} if offline else None
    done = run([sys.executable, "-m", "build", "--wheel", *extra, "--outdir", str(wheelhouse), str(ROOT)],
               timeout=600, env=benv)
    candidates = sorted(wheelhouse.glob("ovo_lab-*.whl"))
    if done.returncode == 0 and candidates:
        return candidates[-1]
    results.append({"product": "ovo-lab", "status": "build_failed",
                    "returncode": done.returncode,
                    "stderr": (done.stderr or done.stdout)[-1200:]})
    return None


def _build_products(wheelhouse: Path, results, offline: bool = False):
    built = {}
    extra = ["--no-isolation"] if offline else []
    benv = {"PIP_NO_INDEX": "1"} if offline else None
    for name, repo, package, import_name, command in PRODUCTS:
        if not repo.is_dir():
            results.append({"product": name, "status": "missing_repo", "repo": str(repo)})
            continue
        done = run([sys.executable, "-m", "build", "--wheel", *extra, "--outdir", str(wheelhouse), str(repo)],
                   timeout=900, env=benv)
        wheels = sorted(wheelhouse.glob(package.replace("-", "_") + "-*.whl"))
        if done.returncode != 0 or not wheels:
            results.append({
                "product": name,
                "status": "build_tooling_unavailable"
                if "No module named build" in (done.stderr or "") else "build_failed",
                "returncode": done.returncode,
                "stderr": (done.stderr or done.stdout)[-1200:],
            })
            continue
        built[name] = wheels[-1]
    return built


def _wheel_version(wheel: Path) -> str:
    """Extract the distribution version from a wheel filename."""
    parts = wheel.name.split("-")
    return parts[1] if len(parts) >= 3 else ""


def _compat_version_check(built, results):
    """The compatibility distribution must carry the unified Verovo version.

    ``verovo-buyer-ledger`` replaces historical wheels that owned ``buyer_ledger``
    files. A lower version number makes ``pip --upgrade`` keep the legacy files,
    so two distributions end up owning the same module. Version equality is the
    guard that keeps the upgrade path monotonic.
    """
    verovo = built.get("verovo")
    compat = built.get("verovo-buyer-ledger")
    if verovo is None or compat is None:
        results.append({
            "product": "*compat-version*", "status": "skipped",
            "detail": "both verovo and verovo-buyer-ledger wheels are required",
        })
        return
    expected = _wheel_version(verovo)
    actual = _wheel_version(compat)
    results.append({
        "product": "*compat-version*",
        "status": "ok" if expected and expected == actual else "version_mismatch",
        "verovo": expected,
        "verovo_buyer_ledger": actual,
        "detail": "verovo-buyer-ledger must equal the unified verovo version",
    })




SKILL_DISTRIBUTIONS = {
    "askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo",
}


def _norm_wheel_rel(base_dir, rel):
    parts = []
    for part in (base_dir + "/" + rel).split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def _markdown_links(text):
    import re

    out = []
    for link in re.findall(r"\]\(([^)]+)\)", text):
        target = link.strip().split()[0].strip("<>").split("#", 1)[0]
        if not target or "://" in target or target.startswith(("mailto:", "data:")):
            continue
        out.append(target)
    for rel in re.findall(r"(?<![\w/.-])(?:\./)?(?:references|scripts)/[A-Za-z0-9_.\-/]+", text):
        out.append(rel)
    return out


def check_wheel_skills(wheel, require_skill=True):
    """Inspect a single wheel's own RECORD for own SKILL.md, links and schemas.md.

    Reading the wheel's own RECORD inherently excludes files owned by dependency
    distributions (such as Playwright's SKILL.md) in site-packages.
    """
    import zipfile

    wheel = Path(wheel)
    out = {"wheel": wheel.name, "skills": [], "broken": [], "status": "ok"}
    try:
        with zipfile.ZipFile(wheel) as zf:
            names = set(zf.namelist())
            rec_names = [n for n in names if n.endswith(".dist-info/RECORD")]
            if not rec_names:
                out.update({"status": "skill_check_failed", "error": "missing RECORD"})
                return out
            record_paths = {
                line.split(",", 1)[0] for line in zf.read(rec_names[0]).decode("utf-8").splitlines() if line.strip()
            }
            skills = sorted(
                p for p in record_paths
                if p.endswith("SKILL.md") and not p.startswith("playwright/") and not p.startswith("vendor/")
            )
            out["skills"] = skills
            if require_skill and not skills:
                out.update({"status": "skill_check_failed", "error": "distribution RECORD has no own SKILL.md"})
            for s in skills:
                if s not in names:
                    out["broken"].append({"skill": s, "link": "<missing from wheel archive>"})
                    continue
                text = zf.read(s).decode("utf-8")
                base = str(Path(s).parent).replace("\\", "/")
                for link in _markdown_links(text):
                    target = _norm_wheel_rel(base, link)
                    if target not in names and not any(n.startswith(target.rstrip("/") + "/") for n in names):
                        out["broken"].append({"skill": s, "link": link, "resolved": target})
            if out["broken"]:
                out["status"] = "skill_check_failed"
            if "growovo" in wheel.name:
                has_schema = any(p == "core/schemas.md" and p in record_paths for p in record_paths)
                out["schemas_md"] = has_schema
                if not has_schema:
                    out["status"] = "skill_check_failed"
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        out.update({"status": "skill_check_failed", "error": str(exc)})
    return out


_INSTALLED_SKILLS_CODE = r"""
import json, sys
from importlib import metadata
from pathlib import Path
import re

names = json.loads(sys.argv[1])
out = {}
for name in names:
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        out[name] = {"ok": False, "error": "distribution not installed"}
        continue
    files = [str(f) for f in (dist.files or ())]
    skills = sorted(f for f in files if f.endswith("SKILL.md") and not f.startswith("playwright/"))
    broken = []
    for s in skills:
        p = Path(dist.locate_file(s))
        if not p.is_file():
            broken.append({"skill": s, "link": "<not on disk>"})
            continue
        txt = p.read_text(encoding="utf-8")
        targets = []
        for link in re.findall(r"\]\(([^)]+)\)", txt):
            t = link.strip().split()[0].strip("<>").split("#", 1)[0]
            if t and "://" not in t and not t.startswith(("mailto:", "data:")):
                targets.append(t)
        targets += re.findall(r"(?<![\w/.-])(?:\./)?(?:references|scripts)/[A-Za-z0-9_.\-/]+", txt)
        for target in targets:
            dest = (p.parent / target).resolve()
            if not dest.is_file() and not dest.is_dir():
                broken.append({"skill": s, "link": target})
    entry = {"skills": skills, "broken": broken,
             "ok": bool(skills) and not broken and (name in names)}
    if name == "growovo":
        schema_files = [f for f in files if f == "core/schemas.md"]
        schema_ok = bool(schema_files) and Path(dist.locate_file(schema_files[0])).is_file()
        entry["schemas_md"] = schema_ok
        entry["ok"] = entry["ok"] and schema_ok
    out[name] = entry
print(json.dumps(out))
"""


def _check_installed_skills(python: Path, work: Path, dist_names, expect_skills=True):
    done = run([python, "-I", "-c", _INSTALLED_SKILLS_CODE, json.dumps(list(dist_names))], cwd=work, timeout=120)
    if done.returncode != 0 or not (done.stdout or "").strip():
        return {"ok": False, "error": ((done.stderr or "") + (done.stdout or ""))[-800:]}
    try:
        data = json.loads(done.stdout.strip().splitlines()[-1])
    except ValueError as exc:
        return {"ok": False, "error": "invalid skill check JSON: %s" % exc}
    if not expect_skills:
        for entry in data.values():
            entry["ok"] = not entry.get("broken")
    return {"ok": all(v.get("ok") for v in data.values()), "distributions": data}


def _standalone(work: Path, wheelhouse: Path, shared_wheel, built, args, results):
    for name, repo, package, import_name, command in PRODUCTS:
        wheel = built.get(name)
        if wheel is None:
            continue
        venv = work / ("standalone-%s" % name)
        created = run([sys.executable, "-m", "venv", str(venv)], timeout=180)
        if created.returncode != 0:
            results.append({"product": name, "status": "venv_failed",
                            "stderr": (created.stderr or created.stdout)[-1200:]})
            continue
        pip = _venv_pip(venv)
        # Standalone install relies on real dependency resolution from the wheelhouse
        # (never pre-injecting ovo-lab behind the product's back), so undeclared
        # shared dependencies surface immediately.
        extra_links = list(getattr(args, "extra_find_links", []) or [])
        full_install = [pip, "install", *(_install_args(args.offline, wheelhouse, extra_find_links=extra_links)), wheel]
        installed = run(full_install, cwd=work, timeout=900)
        used_fallback = False
        if installed.returncode != 0 and args.offline and args.allow_missing_deps:
            install_wheels = [wheel]
            if name == "verovo-buyer-ledger" and built.get("verovo") is not None:
                install_wheels.insert(0, built["verovo"])
            if shared_wheel is not None:
                install_wheels.insert(0, shared_wheel)
            fallback_install = [pip, "install", *(_install_args(args.offline, wheelhouse, allow_missing=True, extra_find_links=extra_links)), *install_wheels]
            installed = run(fallback_install, cwd=work, timeout=900)
            used_fallback = installed.returncode == 0
        if installed.returncode != 0:
            results.append({"product": name, "status": "install_failed",
                            "wheel": wheel.name,
                            "stderr": (installed.stderr or installed.stdout)[-1600:]})
            continue
        dependency = _check_pip(pip, allow_missing=args.allow_missing_deps, work=work)
        row = {"product": name, "wheel": wheel.name, **dependency}
        if used_fallback:
            row["offline_no_deps_fallback"] = True
        python = _venv_python(venv)
        imported = _python_json(python, "import %s" % import_name, work)
        row["import"] = "ok" if imported.returncode == 0 else "failed"
        if imported.returncode != 0:
            row["status"] = "import_failed"
            row["stderr"] = ((imported.stderr or "") + (imported.stdout or ""))[-1200:]
            results.append(row)
            continue
        exe = _script(venv, command[0])
        if not exe.is_file():
            row["status"] = "script_missing"
            results.append(row)
            continue
        done = run([exe] + command[1:], cwd=work, timeout=180)
        row["command"] = " ".join(command)
        row["returncode"] = done.returncode
        row["stdout"] = (done.stdout or "").strip()[-600:]
        if done.returncode != 0:
            row["status"] = "command_failed"
            row["stderr"] = ((done.stderr or "") + (done.stdout or ""))[-1200:]
        if package in SKILL_DISTRIBUTIONS or package == "growovo":
            sk = _check_installed_skills(python, work, [package])
            row["skills"] = sk
            if not sk.get("ok") and row["status"] == "ok":
                row["status"] = "skill_check_failed"
        results.append(row)


def _family(work: Path, wheelhouse: Path, shared_wheel, built, args, results):
    venv = work / "family"
    created = run([sys.executable, "-m", "venv", str(venv)], timeout=180)
    if created.returncode != 0:
        results.append({"product": "*family*", "status": "venv_failed",
                        "stderr": (created.stderr or created.stdout)[-1200:]})
        return
    pip = _venv_pip(venv)
    wheels = list(built.values())
    if shared_wheel is not None:
        wheels.append(shared_wheel)
    extra_links = list(getattr(args, "extra_find_links", []) or [])
    install = run([pip, "install", *(_install_args(args.offline, wheelhouse, extra_find_links=extra_links)), *wheels],
                  cwd=work, timeout=1200)
    install_ok = install.returncode == 0
    install_err = (install.stderr or install.stdout or "")
    fallback_no_deps = []
    if not install_ok and args.offline and args.allow_missing_deps:
        ordered_wheels = []
        if shared_wheel is not None:
            ordered_wheels.append(shared_wheel)
        if built.get("verovo") is not None:
            ordered_wheels.append(built["verovo"])
        for w in wheels:
            if w not in ordered_wheels:
                ordered_wheels.append(w)
        failures = []
        for w in ordered_wheels:
            inst_one = run([pip, "install", *(_install_args(args.offline, wheelhouse, extra_find_links=extra_links)), str(w)],
                           cwd=work, timeout=600)
            if inst_one.returncode != 0:
                retry_one = run([pip, "install", *(_install_args(args.offline, wheelhouse, allow_missing=True, extra_find_links=extra_links)), str(w)],
                                cwd=work, timeout=600)
                if retry_one.returncode != 0:
                    failures.append(w.name)
                    install_err = retry_one.stderr or retry_one.stdout or install_err
                else:
                    fallback_no_deps.append(w.name)
        install_ok = not failures
    if not install_ok:
        results.append({"product": "*family*", "status": "install_failed", "stderr": install_err[-1600:]})
        return
    dependency = _check_pip(pip, allow_missing=args.allow_missing_deps, work=work)
    fam_row = {"product": "*family*", **dependency}
    if fallback_no_deps:
        fam_row["offline_no_deps_fallback"] = fallback_no_deps
    results.append(fam_row)
    python = _venv_python(venv)
    ownership_code = """
import json
from importlib import metadata
mods = %r
owners = {name: set() for name in mods}
scripts = {}
for dist in metadata.distributions():
    dname = (dist.metadata.get('Name') or '').replace('_', '-').lower()
    for f in (dist.files or ()):
        top = str(f).split('/', 1)[0]
        if top in owners:
            owners[top].add(dname)
    for ep in dist.entry_points:
        if ep.group == 'console_scripts':
            scripts.setdefault(ep.name, set()).add(dname)
dup_scripts = {k: sorted(v) for k, v in scripts.items() if len(v) > 1}
print(json.dumps({
    "modules": {k: sorted(v) for k, v in owners.items()},
    "duplicate_console_scripts": dup_scripts,
}))
""" % (tuple(OWNERSHIP),)
    ownership = _python_json(python, ownership_code, work)
    if ownership.returncode != 0:
        results.append({"product": "*ownership*", "status": "import_failed",
                        "stderr": ((ownership.stderr or "") + (ownership.stdout or ""))[-1200:]})
    else:
        try:
            parsed_own = json.loads(ownership.stdout.strip().splitlines()[-1])
            mapping = parsed_own.get("modules") or {}
            dup_scripts = parsed_own.get("duplicate_console_scripts") or {}
        except (ValueError, IndexError):
            mapping = {}
            dup_scripts = {}
        violations = []
        for module, owners in OWNERSHIP.items():
            actual = set(mapping.get(module) or [])
            if actual and actual != owners:
                violations.append("%s owned by %s, expected %s"
                                  % (module, sorted(actual), sorted(owners)))
        for script_name, script_owners in dup_scripts.items():
            violations.append("duplicate console_script %s owned by %s" % (script_name, script_owners))
        shared_rows = _python_json(
            python,
            "import importlib.metadata as m, json; print(json.dumps("
            "[d.version for d in m.distributions() "
            "if (d.metadata.get('Name') or '').replace('_', '-').lower() == 'ovo-lab']))",
            work)
        lab_versions = []
        if shared_rows.returncode == 0:
            try:
                lab_versions = json.loads(shared_rows.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                lab_versions = []
        if len(lab_versions) != 1:
            violations.append("expected one ovo-lab distribution, found %d" % len(lab_versions))
        if violations:
            results.append({"product": "*ownership*", "status": "ownership_conflict",
                            "violations": violations, "mapping": mapping,
                            "duplicate_console_scripts": dup_scripts})
        else:
            results.append({"product": "*ownership*", "status": "ok", "mapping": mapping,
                            "duplicate_console_scripts": {}})
    for name, repo, package, import_name, command in PRODUCTS:
        if name not in built:
            continue
        exe = _script(venv, command[0])
        if not exe.is_file():
            results.append({"product": name, "status": "script_missing", "family": True})
            continue
        done = run([exe] + command[1:], cwd=work, timeout=180)
        results.append({
            "product": name, "family": True,
            "status": "ok" if done.returncode == 0 else "command_failed",
            "command": " ".join(command), "returncode": done.returncode,
            "stdout": (done.stdout or "").strip()[-400:],
            "stderr": ((done.stderr or "") + (done.stdout or ""))[-800:],
        })
    if "verovo-buyer-ledger" in built and "verovo" in built:
        removed = run([pip, "uninstall", "-y", "verovo-buyer-ledger"], cwd=work, timeout=120)
        still_imports = _python_json(
            python, "import buyer_ledger; print(buyer_ledger.__version__)", work)
        ledger = run([_script(venv, "verovo-ledger"), "--help"], cwd=work, timeout=120)
        status = "ok" if removed.returncode == 0 and still_imports.returncode == 0 \
            and ledger.returncode == 0 else "uninstall_conflict"
        results.append({
            "product": "*verovo-compat-uninstall*", "status": status,
            "import_after_uninstall": still_imports.returncode == 0,
            "entry_point_after_uninstall": ledger.returncode == 0,
            "stderr": ((still_imports.stderr or "") + (ledger.stderr or ""))[-800:],
        })
def _family_skills_summary(work: Path, built, results):
    venv = work / "family"
    python = _venv_python(venv)
    if not python.is_file():
        return
    names = sorted(n for n in SKILL_DISTRIBUTIONS if n in built)
    sk = _check_installed_skills(python, work, names)
    results.append({
        "product": "*family-skills*", "stage": "packaged_skills",
        "status": "ok" if sk.get("ok") else "skill_check_failed",
        "detail": json.dumps(sk, ensure_ascii=False)[:1500],
    })


def _runtime_integration(work: Path, results) -> None:
    """Stage 3: exercise real shared-layer scenarios inside the installed family venv."""
    venv = work / "family"
    python = _venv_python(venv)
    if not python.is_file():
        results.append({"product": "*runtime-integration*", "stage": "runtime_integration",
                        "status": "skipped", "detail": "family venv not created"})
        return
    runtime_code = """
import json
from ovo_acceptance import adapters, model
from ovo_content import slide_renderer, html_safety
from ovo_eval import cli as eval_cli
from ovo_runtime import browser
from ovo_telemetry import client

# 1) Acceptance C-01 contracts
cap = adapters.capability_descriptor("folovo")
assert not model.validate_document(cap)
dt = adapters.delegated_task_record(
    task_id="int-1", product="folovo", goal_type="content", goal_ref="brief",
    workspace_id="w1", requested_artifacts=["brief.md"],
)
assert dt["state"] == "awaiting_authorization"

# 2) Content renderer XSS + CSS breakout + strict CSP hash
rendered = slide_renderer.render_html_deck(
    "smoke", [{"title": "S1", "html": "<h1>Safe</h1><script>alert(1)</script>"}],
    css="body{color:#fff}</style><script>alert(2)</script>",
)
assert "<script>alert(1)</script>" not in rendered["html"]
assert "<script>alert(2)</script>" not in rendered["html"]
assert "script-src 'unsafe-inline'" not in rendered["html"]

# 3) Runtime scope isolation
class _NoopTransport:
    def execute(self, action, params):
        return {"text": "ok"}
sess = browser.BrowserSession(
    _NoopTransport(), product="askovo", scope=browser.SCOPE_READ_ONLY, site="example.com",
)
blocked_js = False
try:
    sess.evaluate("alert(1)")
except browser.ScopeViolationError:
    blocked_js = True
assert blocked_js
blocked_cookie = False
try:
    sess.cdp_call("Network.getCookies")
except browser.ScopeViolationError:
    blocked_cookie = True
assert blocked_cookie

print(json.dumps({
    "shared": "ok",
    "grant": browser.AuthorizationGrant.__name__,
    "csp_hash": rendered["rendered_manifest"]["html_safety"]["csp_script_hash"],
    "scope_enforced": True,
}))
"""
    runtime = _python_json(python, runtime_code, work)
    results.append({
        "product": "*runtime-integration*",
        "stage": "runtime_integration",
        "status": "ok" if runtime.returncode == 0 else "runtime_integration_failed",
        "stdout": (runtime.stdout or "").strip()[-400:],
        "stderr": ((runtime.stderr or "") + (runtime.stdout or ""))[-800:],
    })


def _kernel_modes(work: Path, results, binary_arg: str = "") -> None:
    venv = work / "family"
    python = _venv_python(venv)
    if not python.is_file():
        results.append({"product": "*kernel-modes*", "status": "missing_dependencies",
                        "detail": "family venv not installed"})
        return
    candidate = Path(binary_arg) if binary_arg else (_verovo_repo_root() / "kernel-rs/target/release/verovo-kernel")
    code = r"""
import json, os
from verovo_healthcheck import telemetry_identity as ti
docs = [{"source": "litellm", "external_ids": {"request_id": "r1"}}]
mappings = {"requests": [{"id": "req1", "source": "litellm", "request_id": "r1", "attempt_id": "a1"}],
            "attempts": [{"attempt_id": "a1", "operation_id": "op1"}],
            "operations": [{"operation_id": "op1", "task_id": "t1"}], "tasks": [{"task_id": "t1"}]}
fallback = ti.project_identity_chains(docs, mappings, backend="rust", binary="/nonexistent/verovo-kernel")
assert fallback["status"] == "FALLBACK" and fallback["fallback_reason"] == "BINARY_MISSING", fallback
assert fallback["result"]["counts"]["associated"] == 1
print(json.dumps({"fallback": True}))
"""
    fallback_run = run([python, "-c", code], cwd=work, timeout=120)
    results.append({"product": "*kernel-python-fallback*", "status": "ok" if fallback_run.returncode == 0 else "command_failed",
                    "detail": (fallback_run.stderr or fallback_run.stdout)[-600:]})
    if not candidate.is_file():
        results.append({"product": "*kernel-rust-shadow*", "status": "missing_dependencies",
                        "detail": f"kernel binary missing: {candidate}"})
        return
    code_rust = code.replace('binary="/nonexistent/verovo-kernel"', f'binary={str(candidate)!r}')
    code_rust = code_rust.replace('assert fallback["status"] == "FALLBACK" and fallback["fallback_reason"] == "BINARY_MISSING", fallback',
                                  'assert fallback["status"] == "OK" and fallback["backend"] == "rust", fallback\nshadow = ti.project_identity_chains(docs, mappings, backend="shadow", binary=%r)\nassert shadow["status"] == "OK" and shadow["match"], shadow\nassert ti.project_identity_chains(docs, mappings, backend="python")["result"] == shadow["result"]' % str(candidate))
    rust_run = run([python, "-c", code_rust], cwd=work, timeout=120)
    results.append({"product": "*kernel-rust-shadow*", "status": "ok" if rust_run.returncode == 0 else "command_failed",
                    "detail": (rust_run.stderr or rust_run.stdout)[-600:]})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict-deps", action="store_true", default=True,
                        help="pip check failures fail the run (default).")
    parser.add_argument("--allow-missing-deps", action="store_true",
                        help="Report missing dependencies without failing.")
    parser.add_argument("--offline", action="store_true",
                        help="Resolve only from local wheelhouses (no PyPI).")
    parser.add_argument("--extra-find-links", action="append", default=[],
                        help="Extra local wheel directory for offline third-party dependencies (repeatable).")
    parser.add_argument("--shared-from-index", action="store_true",
                        help="Do not preinstall the local shared wheel; resolve ovo-lab from the index.")
    parser.add_argument("--skip-standalone", action="store_true")
    parser.add_argument("--skip-family", action="store_true")
    parser.add_argument("--skip-runtime-integration", action="store_true")
    parser.add_argument("--kernel-modes", action="store_true")
    parser.add_argument("--kernel-binary", default="")
    args = parser.parse_args()
    work = Path(args.work_dir).expanduser() if args.work_dir else Path(
        tempfile.mkdtemp(prefix="ovo-install-check-"))
    work.mkdir(parents=True, exist_ok=True)
    wheelhouse = work / "wheels"
    wheelhouse.mkdir(exist_ok=True)
    results = []
    try:
        shared_wheel = None if args.shared_from_index else _build_shared(wheelhouse, results, offline=args.offline)
        built = _build_products(wheelhouse, results, offline=args.offline)
        _compat_version_check(built, results)
        for name, repo, package, import_name, command in PRODUCTS:
            if name not in built:
                continue
            wcheck = check_wheel_skills(built[name], require_skill=(package in SKILL_DISTRIBUTIONS))
            results.append({
                "product": name, "stage": "wheel_record_skill",
                "status": wcheck["status"], "skills": wcheck.get("skills"),
                "broken": wcheck.get("broken"), "detail": wcheck.get("error") or "",
            })
        if not args.skip_standalone:
            _standalone(work, wheelhouse, shared_wheel, built, args, results)
        if not args.skip_family:
            _family(work, wheelhouse, shared_wheel, built, args, results)
            _family_skills_summary(work, built, results)
        if not args.skip_family and not args.skip_runtime_integration:
            _runtime_integration(work, results)
        if args.kernel_modes:
            _kernel_modes(work, results, args.kernel_binary)
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)
    payload = {
        "schema": "ovo.install-check/2",
        "work_dir": str(work),
        "mode": {"offline": args.offline, "shared_from_index": args.shared_from_index,
                 "allow_missing_deps": args.allow_missing_deps,
                 "extra_find_links": args.extra_find_links},
        "status": "PASS" if results and all(row["status"] == "ok" for row in results) else "FAIL",
        "products": results,
        "boundary": "验证 wheel 构建、独立/家族安装、真实依赖解析、pip check、模块归属、兼容包卸载与共享模块导入；不证明真实任务、外部服务、浏览器登录态或可选系统工具可用。",
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("安装检查：%s" % payload["status"])
        for row in results:
            print("- %-28s %-20s %s" % (row.get("product"), row.get("status"),
                                        row.get("stdout") or row.get("detail")
                                        or row.get("stderr") or ""))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
