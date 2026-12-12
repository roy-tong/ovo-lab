"""Load independently versioned My Taste modules from its manifest."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

SCHEMA = "ovo.voice-capabilities/1"
MANIFEST_SCHEMA = "my-taste.modules/1"
LEGACY_MANIFEST_SCHEMA = "my-voice.modules/1"
MODULES = ("voice_profile", "writing_engine", "creative_direction", "document_renderer")
VOICE_MODULES = ("voice_profile", "writing_engine")
TASTE_MODULES = ("creative_direction", "document_renderer")
SPLIT_MANIFESTS = {
    "voice": ("my-voice.manifest.json", "voice-manifest.json", "manifest.voice.json"),
    "taste": ("my-taste.manifest.json", "taste-manifest.json", "manifest.taste.json"),
}
BOUNDARY = "能力发现不等于已接入；按需加载单个模块，不复制凭据或私人记忆"


def _home(home=None) -> Optional[Path]:
    for value in (home, os.environ.get("OVO_MYTASTE_HOME"),
                  os.environ.get("MYTASTE_HOME"), os.environ.get("OVO_MYVOICE_HOME"),
                  os.environ.get("MYVOICE_HOME")):
        if value:
            path = Path(value).expanduser()
            if path.is_dir():
                return path
    for candidate in (
        Path.home() / ".agents" / "skills" / "my-taste",
        Path.home() / ".config" / "ovo" / "my-taste",
        Path.home() / ".codex" / "skills" / "my-taste",
        Path.home() / ".agents" / "skills" / "my-voice",
        Path.home() / ".config" / "ovo" / "my-voice",
    ):
        if candidate.is_dir():
            return candidate
    return None


def _manifest_data(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict) or data.get("schema") not in (MANIFEST_SCHEMA, LEGACY_MANIFEST_SCHEMA):
        raise ValueError("My Taste manifest schema must be %s" % MANIFEST_SCHEMA)
    if not str(data.get("version") or "").strip():
        raise ValueError("My Taste manifest version is required")
    modules = data.get("modules")
    if not isinstance(modules, dict):
        raise ValueError("My Taste manifest modules must be an object")
    return data


def module_kind(name: str) -> str:
    if name in VOICE_MODULES:
        return "voice"
    if name in TASTE_MODULES:
        return "taste"
    raise ValueError("unknown My Taste module: %s" % name)


def _manifest(home: Path) -> Dict[str, Any]:
    path = home / "manifest.json"
    if not path.is_file():
        raise ValueError("My Taste manifest.json is required")
    return _manifest_data(json.loads(path.read_bytes()))


def _manifest_for_module(home: Path, name: str):
    """Prefer a split manifest that declares the requested module."""
    candidates = [home / filename for filename in SPLIT_MANIFESTS[module_kind(name)]]
    candidates.append(home / "manifest.json")
    last_error = "My Taste module %s is unavailable: not declared" % name
    seen = set()
    for path in candidates:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            raw = path.read_bytes()
            data = _manifest_data(json.loads(raw))
        except (OSError, ValueError) as exc:
            last_error = str(exc)
            continue
        spec = (data.get("modules") or {}).get(name)
        if spec is None:
            last_error = "My Taste module %s is unavailable: not declared" % name
            continue
        return path, raw, data, spec
    raise ValueError(last_error)


def _declared_file(home: Path, value: Any, kind: str) -> Path:
    if not str(value or "").strip():
        raise ValueError("module %s is required" % kind)
    root = home.resolve()
    path = (home / str(value)).resolve()
    if root != path and root not in path.parents:
        raise ValueError("module %s must stay inside My Taste home" % kind)
    if not path.is_file():
        raise ValueError("module %s does not exist: %s" % (kind, value))
    return path


def _entry(home: Path, spec: Dict[str, Any]) -> Path:
    if not isinstance(spec, dict):
        raise ValueError("module declaration must be an object")
    for key in ("version", "entry"):
        if not str(spec.get(key) or "").strip():
            raise ValueError("module %s is required" % key)
    for key in ("inputs", "outputs"):
        if not isinstance(spec.get(key), list):
            raise ValueError("module %s must be an array" % key)
    return _declared_file(home, spec["entry"], "entry")


def _sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def discover(home=None) -> Dict[str, Any]:
    root = _home(home)
    if root is None:
        return {"schema": SCHEMA, "home": "", "version": "", "modules": {},
                "available": {name: False for name in MODULES},
                "missing": list(MODULES), "reason": "My Taste home not found",
                "boundary": BOUNDARY}
    modules = {}
    versions = []
    try:
        combined = None
        combined_path = root / "manifest.json"
        if combined_path.is_file():
            combined = _manifest_data(json.loads(combined_path.read_bytes()))
            versions.append(str(combined["version"]))
        for name in MODULES:
            try:
                _path, _raw, manifest, spec = _manifest_for_module(root, name)
            except ValueError:
                if combined is None:
                    continue
                spec = (combined.get("modules") or {}).get(name)
                if spec is None:
                    continue
                manifest = combined
            if not isinstance(spec, dict):
                continue
            entry = _entry(root, spec)
            modules[name] = {"version": str(spec["version"]), "entry": str(entry),
                             "inputs": list(spec["inputs"]), "outputs": list(spec["outputs"]),
                             "manifest_kind": module_kind(name)}
            if str(manifest["version"]) not in versions:
                versions.append(str(manifest["version"]))
    except (OSError, ValueError) as exc:
        return {"schema": SCHEMA, "home": str(root), "version": "", "modules": {},
                "available": {name: False for name in MODULES},
                "missing": list(MODULES), "reason": str(exc), "boundary": BOUNDARY}
    if not modules:
        return {"schema": SCHEMA, "home": str(root), "version": "",
                "modules": {}, "available": {name: False for name in MODULES},
                "missing": list(MODULES),
                "reason": "My Taste manifest.json is required", "boundary": BOUNDARY}
    return {"schema": SCHEMA, "home": str(root), "version": versions[0] if versions else "",
            "modules": modules,
            "available": {name: name in modules for name in MODULES},
            "missing": [name for name in MODULES if name not in modules],
            "boundary": BOUNDARY}


def load_module_record(name: str, home=None) -> Dict[str, Any]:
    """Load one declared module and bind its text to exact on-disk identities."""
    if name not in MODULES:
        raise ValueError("unknown My Taste module: %s" % name)
    root = _home(home)
    if root is None:
        raise ValueError("My Taste module %s is unavailable: My Taste home not found" % name)
    manifest_path, manifest_bytes, manifest, spec = _manifest_for_module(root, name)
    entry = _entry(root, spec)
    entry_bytes = entry.read_bytes()
    declarations = spec.get("executables") or []
    if not isinstance(declarations, list):
        raise ValueError("module executables must be an array")
    executables = []
    for declaration in declarations:
        path = _declared_file(root, declaration, "executable")
        executables.append({
            "path": str(path),
            "sha256": _sha256(path.read_bytes()),
        })
    return {
        "name": name,
        "home": str(root),
        "text": entry_bytes.decode("utf-8"),
        "manifest_path": str(manifest_path),
        "manifest_version": str(manifest["version"]),
        "manifest_kind": module_kind(name),
        "module_version": str(spec["version"]),
        "version": str(spec["version"]),
        "entry": str(entry),
        "inputs": list(spec["inputs"]),
        "outputs": list(spec["outputs"]),
        "manifest_sha256": _sha256(manifest_bytes),
        "entry_sha256": _sha256(entry_bytes),
        "executables": executables,
    }


def load_module(name: str, home=None) -> str:
    if name not in MODULES:
        raise ValueError("unknown My Taste module: %s" % name)
    found = discover(home)
    if name not in found["modules"]:
        raise ValueError("My Taste module %s is unavailable: %s" %
                         (name, found.get("reason") or "not declared"))
    return Path(found["modules"][name]["entry"]).read_text(encoding="utf-8")
