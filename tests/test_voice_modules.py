#!/usr/bin/env python3
"""S-02: discover My Taste modules without loading the whole skill."""
import hashlib
import tempfile
import unittest
import json
from pathlib import Path
from unittest import mock

from ovo_content import voice_modules


class VoiceModuleDiscoveryTest(unittest.TestCase):
    def test_manifest_declares_independent_versioned_modules_and_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            manifest = {"schema": "my-taste.modules/1", "version": "3.0.0", "modules": {}}
            for name in voice_modules.MODULES:
                module_dir = home / "modules" / name
                module_dir.mkdir(parents=True)
                (module_dir / "SKILL.md").write_text(name, encoding="utf-8")
                manifest["modules"][name] = {
                    "version": "1.0.0", "entry": "modules/%s/SKILL.md" % name,
                    "inputs": ["task"], "outputs": ["result"],
                }
            (home / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            got = voice_modules.discover(home)
            loaded = voice_modules.load_module("creative_direction", home=home)
        self.assertEqual([], got["missing"])
        self.assertEqual("3.0.0", got["version"])
        self.assertEqual("1.0.0", got["modules"]["creative_direction"]["version"])
        self.assertEqual("creative_direction", loaded.strip())

    def test_discovers_previous_manifest_from_existing_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            manifest_bytes, _, _ = self._record_fixture(home)
            path = home / "manifest.json"
            historical_manifest = manifest_bytes.replace(b"my-taste.modules/1", b"my-voice.modules/1")
            path.write_bytes(historical_manifest)
            with mock.patch.dict("os.environ", {"MYVOICE_HOME": str(home)}, clear=True):
                record = voice_modules.load_module_record("creative_direction")
            self.assertEqual("actual creative direction\n", record["text"])
            self.assertEqual(historical_manifest, path.read_bytes())

    def test_manifest_is_required_instead_of_guessing_from_filenames(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "references").mkdir()
            (home / "references" / "voice-creative-design.md").write_text("x", encoding="utf-8")
            got = voice_modules.discover(home)
        self.assertEqual(list(voice_modules.MODULES), got["missing"])
        self.assertIn("manifest", got["reason"])

    def _record_fixture(self, home: Path):
        entry = home / "unconventional" / "direction.txt"
        entry.parent.mkdir()
        entry.write_text("actual creative direction\n", encoding="utf-8")
        executable = home / "bin" / "render-anything.py"
        executable.parent.mkdir()
        executable.write_text("# actual renderer\n", encoding="utf-8")
        manifest = {
            "schema": "my-taste.modules/1", "version": "8.1.2",
            "modules": {"creative_direction": {
                "version": "3.4.5", "entry": "unconventional/direction.txt",
                "inputs": ["task"], "outputs": ["contract"],
                "executables": ["bin/render-anything.py"],
            }},
        }
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
        (home / "manifest.json").write_bytes(manifest_bytes)
        return manifest_bytes, entry, executable

    def test_load_module_record_returns_actual_identity_and_full_hashes(self):
        loader = getattr(voice_modules, "load_module_record", None)
        self.assertTrue(callable(loader), "load_module_record is missing")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            manifest_bytes, entry, executable = self._record_fixture(home)
            record = loader("creative_direction", home=home)
            legacy_text = voice_modules.load_module("creative_direction", home=home)
            entry_digest = "sha256:" + hashlib.sha256(entry.read_bytes()).hexdigest()
            executable_digest = "sha256:" + hashlib.sha256(executable.read_bytes()).hexdigest()
        digest = lambda data: "sha256:" + hashlib.sha256(data).hexdigest()
        self.assertEqual("actual creative direction\n", record["text"])
        self.assertEqual("actual creative direction\n", legacy_text)
        self.assertEqual("8.1.2", record["manifest_version"])
        self.assertEqual("3.4.5", record["module_version"])
        self.assertEqual(str(entry.resolve()), record["entry"])
        self.assertEqual(digest(manifest_bytes), record["manifest_sha256"])
        self.assertEqual(entry_digest, record["entry_sha256"])
        self.assertEqual(str(executable.resolve()), record["executables"][0]["path"])
        self.assertEqual(executable_digest, record["executables"][0]["sha256"])
        self.assertRegex(record["manifest_sha256"], r"^sha256:[0-9a-f]{64}$")
        self.assertRegex(record["entry_sha256"], r"^sha256:[0-9a-f]{64}$")
        self.assertRegex(record["executables"][0]["sha256"], r"^sha256:[0-9a-f]{64}$")

    def test_load_module_record_parses_and_hashes_one_manifest_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            manifest_bytes, _, _ = self._record_fixture(home)
            manifest_path = home / "manifest.json"
            original_bytes = Path.read_bytes
            original_text = Path.read_text
            reads = []

            def tracked_bytes(path, *args, **kwargs):
                if path == manifest_path:
                    reads.append("bytes")
                return original_bytes(path, *args, **kwargs)

            def tracked_text(path, *args, **kwargs):
                if path == manifest_path:
                    reads.append("text")
                    if len(reads) > 1:
                        changed = json.loads(manifest_bytes.decode("utf-8"))
                        changed["version"] = "9.9.9-mutated"
                        return json.dumps(changed)
                return original_text(path, *args, **kwargs)

            with mock.patch.object(Path, "read_bytes", new=tracked_bytes), \
                 mock.patch.object(Path, "read_text", new=tracked_text):
                record = voice_modules.load_module_record("creative_direction", home=home)
        self.assertEqual(["bytes"], reads)
        self.assertEqual("8.1.2", record["manifest_version"])
        self.assertEqual("sha256:" + hashlib.sha256(manifest_bytes).hexdigest(),
                         record["manifest_sha256"])

    def test_load_module_record_rejects_entry_escape(self):
        loader = getattr(voice_modules, "load_module_record", None)
        self.assertTrue(callable(loader), "load_module_record is missing")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            (root / "outside.md").write_text("outside", encoding="utf-8")
            (home / "manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "1",
                "modules": {"creative_direction": {
                    "version": "1", "entry": "../outside.md", "inputs": [], "outputs": [],
                }},
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inside"):
                loader("creative_direction", home=home)

    def test_load_module_record_rejects_executable_escape(self):
        loader = getattr(voice_modules, "load_module_record", None)
        self.assertTrue(callable(loader), "load_module_record is missing")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            (home / "module.md").write_text("inside", encoding="utf-8")
            (root / "outside.py").write_text("outside", encoding="utf-8")
            (home / "manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "1",
                "modules": {"document_renderer": {
                    "version": "1", "entry": "module.md", "inputs": [], "outputs": [],
                    "executables": ["../outside.py"],
                }},
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inside"):
                loader("document_renderer", home=home)


if __name__ == "__main__":
    unittest.main()


class SplitManifestTest(unittest.TestCase):
    def test_independent_voice_and_taste_manifests_are_discovered(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "voice.md").write_text("voice text", encoding="utf-8")
            (home / "taste.md").write_text("taste text", encoding="utf-8")
            (home / "voice-manifest.json").write_text(json.dumps({
                "schema": "my-voice.modules/1", "version": "1.2.0",
                "modules": {"voice_profile": {
                    "version": "1.2.0", "entry": "voice.md",
                    "inputs": [], "outputs": [],
                }},
            }), encoding="utf-8")
            (home / "taste-manifest.json").write_text(json.dumps({
                "schema": "my-taste.modules/1", "version": "2.1.0",
                "modules": {"creative_direction": {
                    "version": "2.1.0", "entry": "taste.md",
                    "inputs": [], "outputs": [],
                }},
            }), encoding="utf-8")
            found = voice_modules.discover(home)
            voice = voice_modules.load_module_record("voice_profile", home=home)
            taste = voice_modules.load_module_record("creative_direction", home=home)
        self.assertEqual({"voice_profile", "creative_direction"}, set(found["modules"]))
        self.assertEqual("voice", voice["manifest_kind"])
        self.assertEqual("taste", taste["manifest_kind"])
        self.assertTrue(voice["manifest_path"].endswith("voice-manifest.json"))
        self.assertTrue(taste["manifest_path"].endswith("taste-manifest.json"))
