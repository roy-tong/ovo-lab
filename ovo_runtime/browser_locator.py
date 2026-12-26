"""Locate a local Chromium/Chrome executable without mutating user profiles.

Priority:
1. Explicit env override (`OVO_BROWSER_BIN` / `CHROME_BIN`)
2. Standard system Chrome / Edge / Chromium / Brave installs (macOS/Linux/Windows)
3. `shutil.which` candidates on PATH
4. Playwright cached browser directory (read-only lookup, never downloads)
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

ENV_OVERRIDES = ("OVO_BROWSER_BIN", "CHROME_BIN", "CHROMIUM_BIN")

POSIX_BIN_NAMES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "brave-browser",
    "microsoft-edge",
)

MACOS_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)

WINDOWS_SUBPATHS = (
    r"Google\Chrome\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
    r"Chromium\Application\chrome.exe",
)


def _is_usable(path: Path) -> bool:
    try:
        return path.is_file() and (os.name == "nt" or os.access(path, os.X_OK))
    except OSError:
        return False


def _playwright_cache_candidates() -> List[Path]:
    roots: List[Path] = []
    env_root = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_root and env_root != "0":
        roots.append(Path(env_root))
    home = Path.home()
    roots.extend([
        home / "Library" / "Caches" / "ms-playwright",
        home / ".cache" / "ms-playwright",
        home / "AppData" / "Local" / "ms-playwright",
    ])
    found: List[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for pat in (
            "chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
            "chromium-*/chrome-mac/Chromium.app/Contents/MacOS/Chromium",
            "chromium-*/chrome-linux/chrome",
            "chromium-*/chrome-win/chrome.exe",
        ):
            found.extend(sorted(root.glob(pat), reverse=True))
    return found


def locate_browser() -> Dict[str, Optional[str]]:
    """Return `{"executable": path|None, "source": str, "detail": str}`."""
    for key in ENV_OVERRIDES:
        raw = os.environ.get(key)
        if raw:
            p = Path(raw).expanduser()
            if _is_usable(p):
                return {"executable": str(p), "source": f"env:{key}", "detail": ""}
            return {
                "executable": None,
                "source": f"env:{key}_missing",
                "detail": f"{key}={raw} is not an executable file",
            }

    if sys.platform == "darwin":
        for raw in MACOS_CANDIDATES:
            p = Path(raw)
            if _is_usable(p):
                return {"executable": str(p), "source": "system_macos", "detail": ""}
    elif os.name == "nt":
        for base_env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(base_env)
            if not base:
                continue
            for sub in WINDOWS_SUBPATHS:
                p = Path(base) / sub
                if _is_usable(p):
                    return {"executable": str(p), "source": f"system_windows:{base_env}", "detail": ""}

    for name in POSIX_BIN_NAMES:
        hit = shutil.which(name)
        if hit and _is_usable(Path(hit)):
            return {"executable": hit, "source": "path", "detail": ""}

    for p in _playwright_cache_candidates():
        if _is_usable(p):
            return {"executable": str(p), "source": "playwright_cache", "detail": ""}

    return {
        "executable": None,
        "source": "missing",
        "detail": (
            "No local Chromium/Chrome found. Core offline CLI works without a browser. "
            "Install Chrome or run `pip install growovo[browser]` for CDP channels."
        ),
    }


def find_browser_executable() -> Optional[str]:
    return locate_browser()["executable"]
