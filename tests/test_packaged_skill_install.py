"""F-PKG-01 / F-PKG-02: wheel RECORD and installed-path Skill/schema checks (offline)."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import install_check as ic  # noqa: E402

REPO_MAP = {
    "askovo": ("Askovo", "askovo"),
    "folovo": ("Folovo", "folovo"),
    "verovo": ("Verovo/代码仓库", "verovo"),
    "growovo": ("Growovo/代码仓库/Growovo", "growovo"),
    "vidovo": ("Vidovo/360-agent", "vidovo"),
    "resovo": ("Resovo", "resovo"),
    "adovo": ("Adovo", "adovo"),
}


def _offline_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
    env.update({"PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1"})
    return env


class PackagedSkillInstallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="ovo-skill-pkg-")
        cls.work = Path(cls.tmp.name)
        cls.wheelhouse = cls.work / "wheels"
        cls.wheelhouse.mkdir()
        build_py = shutil.which("python3") or "/usr/bin/python3"
        py312 = shutil.which("python3.12") or sys.executable
        cls.py312 = py312
        cls.built = {}
        for name, (rel, pkg) in REPO_MAP.items():
            repo = ic.FAMILY / rel
            if not repo.is_dir():
                continue
            proc = subprocess.run(
                [build_py, "-m", "build", "--wheel", "--no-isolation", "-o", str(cls.wheelhouse), str(repo)],
                capture_output=True, text=True, env=_offline_env(), timeout=300,
            )
            if proc.returncode != 0:
                raise AssertionError(f"wheel build failed for {name}: {proc.stderr[-1000:]}")
            wheels = sorted(cls.wheelhouse.glob(pkg + "-*.whl"), key=lambda p: p.stat().st_mtime)
            cls.built[name] = wheels[-1]
        if not cls.built:
            cls.tmp.cleanup()
            raise unittest.SkipTest("sibling product checkouts not present in standalone ovo-lab CI")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_all_seven_wheels_carry_own_skills_in_record_and_valid_links(self):
        for name, whl in self.built.items():
            check = ic.check_wheel_skills(whl, require_skill=True)
            self.assertEqual("ok", check["status"], (name, check))

    def test_tampered_wheel_missing_reference_or_skill_is_caught(self):
        whl = self.built.get("folovo") or next(iter(self.built.values()))
        # 1. Remove a referenced reference file from archive while leaving RECORD/skill link -> broken link.
        tampered1 = self.work / "tampered_missing_ref.whl"
        with zipfile.ZipFile(whl) as zin, zipfile.ZipFile(tampered1, "w") as zout:
            for item in zin.infolist():
                if item.filename == "folovo/_skills/scripts/folovo":
                    continue
                zout.writestr(item, zin.read(item.filename))
        c1 = ic.check_wheel_skills(tampered1)
        self.assertEqual("skill_check_failed", c1["status"])
        self.assertTrue(c1["broken"])

        # 2. Wheel stripped of own SKILL.md -> fails own-skill requirement even if other packages' skills exist.
        tampered2 = self.work / "tampered_no_skill.whl"
        with zipfile.ZipFile(whl) as zin, zipfile.ZipFile(tampered2, "w") as zout:
            for item in zin.infolist():
                if item.filename.endswith("SKILL.md"):
                    continue
                if item.filename.endswith(".dist-info/RECORD"):
                    lines = [ln for ln in zin.read(item.filename).decode().splitlines() if not ln.split(",")[0].endswith("SKILL.md")]
                    zout.writestr(item, ("\n".join(lines) + "\n").encode())
                    continue
                zout.writestr(item, zin.read(item.filename))
        c2 = ic.check_wheel_skills(tampered2)
        self.assertEqual("skill_check_failed", c2["status"])

    def test_seven_standalone_wheel_unpacks_and_family_install_discover_skills_offline(self):
        # Pure wheel unpack into isolated venv site-packages preserves dist-info RECORD metadata.
        standalone_roots = {}
        for name, whl in self.built.items():
            sdir = self.work / ("standalone-" + name)
            subprocess.run([self.py312, "-m", "venv", str(sdir)], check=True, capture_output=True, env=_offline_env())
            site = subprocess.run(
                [str(sdir / "bin" / "python"), "-I", "-c", "import site; print(site.getsitepackages()[0])"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            with zipfile.ZipFile(whl) as zf:
                zf.extractall(site)
            pkg = REPO_MAP[name][1]
            sk = ic._check_installed_skills(sdir / "bin" / "python", self.work, [pkg])
            self.assertTrue(sk["ok"], (name, sk))
            standalone_roots[name] = sdir

        # Family combined venv via real pip install (--no-index --no-deps) to check metadata ownership & modules.
        fvenv = self.work / "family-combined"
        subprocess.run([self.py312, "-m", "venv", str(fvenv)], check=True, capture_output=True, env=_offline_env())
        py = fvenv / "bin" / "python"
        cmd = [str(py), "-m", "pip", "install", "--no-index", "--no-deps"] + [str(w) for w in self.built.values()]
        inst = subprocess.run(cmd, capture_output=True, text=True, env=_offline_env(), timeout=300)
        self.assertEqual(0, inst.returncode, inst.stderr[-1000:])
        sk = ic._check_installed_skills(py, self.work, sorted(ic.SKILL_DISTRIBUTIONS))
        self.assertTrue(sk["ok"], sk)

        # Explicit Skill discovery and install entry from installed wheel (never writes host config implicitly).
        skill_env = {k: v for k, v in _offline_env().items()}
        skill_env["HOME"] = str(self.work / "fake-home")
        r_path = subprocess.run(
            [str(py), "-I", "-m", "adovo.cli", "skill", "path"],
            cwd=str(self.work), env=skill_env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(0, r_path.returncode, r_path.stderr)
        sp_payload = json.loads(r_path.stdout)
        self.assertEqual([], sp_payload["missing_references"])
        self.assertTrue(Path(sp_payload["playbooks_reference"]).is_file())
        target_skill = self.work / "installed-skill-target"
        r_inst = subprocess.run(
            [str(py), "-I", "-m", "adovo.cli", "skill", "install", "--target", str(target_skill)],
            cwd=str(self.work), env=skill_env, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(0, r_inst.returncode, r_inst.stderr)
        self.assertTrue((target_skill / "SKILL.md").is_file())
        self.assertTrue((target_skill / "references" / "multichannel-paid-media-playbooks.md").is_file())

        # Zero-dependency CLI smoke from outside source checkout in -I isolated mode.
        for code, mod, flag in (("adovo", "adovo.cli", "--version"), ("resovo", "resovo.cli", "--version")):
            # Install just that wheel into a fresh isolated dir so no sibling source leaks via cwd.
            sdir = standalone_roots.get(code)
            site = subprocess.run(
                [str(sdir / "bin" / "python"), "-I", "-c", "import site; print(site.getsitepackages()[0])"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            probe = subprocess.run(
                [str(sdir / "bin" / "python"), "-I", "-c",
                 f"import {mod}; raise SystemExit({mod}.main(['{flag}']))"],
                cwd=str(self.work), capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(0, probe.returncode, (code, probe.stderr))


if __name__ == "__main__":
    unittest.main()
