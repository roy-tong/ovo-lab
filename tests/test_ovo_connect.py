from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase

OVO_LAB = Path(__file__).resolve().parents[1]
LAUNCHER = OVO_LAB / "verifier-rs" / "target" / "release" / "ovo"


class OvoLauncherTest(TestCase):
    def _run(self, args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(LAUNCHER), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_doctor_fix_and_connect_disconnect_all_hosts(self) -> None:
        if not LAUNCHER.is_file():
            self.skipTest("ovo-launcher release binary not built")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ovo_home = home / ".ovo"
            # Pre-create config parent markers so connect discovers all 6 hosts in temp HOME
            (home / ".claude").mkdir(parents=True, exist_ok=True)
            for rel in (
                ".claude.json",
                ".cursor/mcp.json",
                ".codex/config.toml",
                ".kimi-code/config.toml",
                ".gemini/antigravity/mcp_config.json",
                "Library/Application Support/Claude/claude_desktop_config.json",
            ):
                p = home / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("" if p.suffix == ".toml" else "{}", encoding="utf-8")

            env = {
                "PATH": "/usr/bin:/bin",
                "HOME": str(home),
                "OVO_HOME": str(ovo_home),
            }
            doc = self._run(["doctor", "--fix", "--json"], env)
            self.assertEqual(doc.returncode, 0, doc.stderr + doc.stdout)
            payload = json.loads(doc.stdout)
            self.assertEqual(payload["schema"], "ovo.preflight/1")
            self.assertIn(payload["status"], ("PASS", "PASS_WITH_GAP"))
            self.assertTrue((ovo_home / "bin" / "askovo").is_file())
            self.assertTrue((ovo_home / "bin" / "mkt").is_file())

            conn = self._run(["connect", "--auto", "--skip-handshake", "--json"], env)
            self.assertEqual(conn.returncode, 0, conn.stderr + conn.stdout)
            conn_data = json.loads(conn.stdout)
            self.assertEqual(conn_data.get("hosts_detected"), 6)
            self.assertEqual(len(conn_data.get("receipts", [])), 6)
            # Idempotency check
            conn2 = self._run(["connect", "--auto", "--skip-handshake", "--json"], env)
            self.assertEqual(conn2.returncode, 0, conn2.stderr + conn2.stdout)

            disc = self._run(["connect", "--disconnect", "--auto", "--skip-handshake", "--json"], env)
            self.assertEqual(disc.returncode, 0, disc.stderr + disc.stdout)
            # Ensure backups or clean JSON preserved
            self.assertTrue((home / ".claude.json").is_file())
            self.assertIsInstance(json.loads((home / ".claude.json").read_text(encoding="utf-8")), dict)

    def test_preserves_conflicting_user_entries_and_original_backup(self) -> None:
        if not LAUNCHER.is_file():
            self.skipTest("ovo-launcher release binary not built")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ovo_home = home / ".ovo"
            cursor_cfg = home / ".cursor" / "mcp.json"
            cursor_cfg.parent.mkdir(parents=True, exist_ok=True)
            orig_cursor = {
                "mcpServers": {
                    "ovo-growovo": {"command": "/usr/local/bin/my-custom-growovo", "args": ["--user"]},
                    "other": {"command": "/usr/local/bin/other", "args": []},
                }
            }
            cursor_orig_text = json.dumps(orig_cursor, indent=2) + "\n"
            cursor_cfg.write_text(cursor_orig_text, encoding="utf-8")

            codex_cfg = home / ".codex" / "config.toml"
            codex_cfg.parent.mkdir(parents=True, exist_ok=True)
            codex_orig_text = '[mcp_servers.ovo-growovo]\ncommand = "/usr/local/bin/my-custom-growovo"\nargs = ["--user"]\n'
            codex_cfg.write_text(codex_orig_text, encoding="utf-8")

            env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "OVO_HOME": str(ovo_home)}
            # Connect twice — original backup and pre-existing user entries must survive untouched.
            r1 = self._run(["connect", "--auto", "--skip-handshake", "--json"], env)
            self.assertEqual(r1.returncode, 0, r1.stderr + r1.stdout)
            r2 = self._run(["connect", "--auto", "--skip-handshake", "--json"], env)
            self.assertEqual(r2.returncode, 0, r2.stderr + r2.stdout)

            bak_cursor = cursor_cfg.with_suffix(".json.ovo.bak")
            self.assertEqual(bak_cursor.read_text(encoding="utf-8"), cursor_orig_text)
            cur_after = json.loads(cursor_cfg.read_text(encoding="utf-8"))
            self.assertEqual(cur_after["mcpServers"]["ovo-growovo"]["command"], "/usr/local/bin/my-custom-growovo")
            self.assertIn("ovo-askovo", cur_after["mcpServers"])

            # Codex TOML must parse cleanly with zero duplicate tables.
            import tomllib
            parsed_toml = tomllib.loads(codex_cfg.read_text(encoding="utf-8"))
            self.assertEqual(parsed_toml["mcp_servers"]["ovo-growovo"]["command"], "/usr/local/bin/my-custom-growovo")
            self.assertIn("ovo-askovo", parsed_toml["mcp_servers"])

            # Disconnect removes only OVO-managed entries; user's ovo-growovo & other stay intact.
            disc = self._run(["connect", "--disconnect", "--auto", "--skip-handshake", "--json"], env)
            self.assertEqual(disc.returncode, 0, disc.stderr + disc.stdout)
            cur_disc = json.loads(cursor_cfg.read_text(encoding="utf-8"))
            self.assertEqual(cur_disc["mcpServers"]["ovo-growovo"]["command"], "/usr/local/bin/my-custom-growovo")
            self.assertIn("other", cur_disc["mcpServers"])
            self.assertNotIn("ovo-askovo", cur_disc["mcpServers"])
            parsed_disc = tomllib.loads(codex_cfg.read_text(encoding="utf-8"))
            self.assertEqual(parsed_disc["mcp_servers"]["ovo-growovo"]["command"], "/usr/local/bin/my-custom-growovo")
            self.assertNotIn("ovo-askovo", parsed_disc["mcp_servers"])

            # verify-only with missing binaries MUST return non-zero.
            ver = self._run(["connect", "--verify-only", "--auto", "--json"], env)
            self.assertNotEqual(ver.returncode, 0, ver.stdout)

    def test_verify_bundle_in_process(self) -> None:
        if not LAUNCHER.is_file():
            self.skipTest("ovo-launcher release binary not built")
        sample = OVO_LAB / "examples" / "valid-bundle.json"
        if not sample.is_file():
            self.skipTest("valid-bundle.json not found")
        res = self._run(["verify", "bundle", str(sample), "--json"], {"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "")})
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertEqual(json.loads(res.stdout)["verdict"], "PASS")
