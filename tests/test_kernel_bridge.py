from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from ovo_acceptance import kernel_bridge as kb


class KernelBridgeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = Path(self.tmp.name) / "fake-kernel.py"
        self._write_fake('value = payload["value"] * 2\n')

    def _write_fake(self, body):
        script = Path(self.tmp.name) / "kernel_impl.py"
        script.write_text("import json, sys, time\npayload = json.load(sys.stdin)\n" + body + "\nprint(json.dumps(value))\n", encoding="utf-8")
        self.bin.write_text('#!/bin/sh\nexec "' + __import__("sys").executable + '" "' + str(script) + '"\n', encoding="utf-8")
        self.bin.chmod(self.bin.stat().st_mode | stat.S_IXUSR)

    def test_python_mode(self):
        out = kb.call("double", {"value": 3}, lambda p: p["value"] * 2, backend="python")
        self.assertEqual(6, out["result"])
        self.assertEqual("python", out["backend"])

    def test_rust_mode(self):
        out = kb.call("double", {"value": 4}, lambda p: p["value"] * 2, binary=str(self.bin), backend="rust")
        self.assertEqual(8, out["result"])
        self.assertEqual("rust", out["backend"])

    def test_shadow_match(self):
        out = kb.call("double", {"value": 5}, lambda p: p["value"] * 2, binary=str(self.bin), backend="shadow")
        self.assertTrue(out["match"])
        self.assertEqual("OK", out["status"])

    def test_shadow_mismatch_strict_and_reported(self):
        self._write_fake('value = payload["value"] + 1\n')
        out = kb.call("double", {"value": 5}, lambda p: p["value"] * 2, binary=str(self.bin), backend="shadow")
        self.assertFalse(out["match"])
        self.assertEqual("SHADOW_MISMATCH", out["status"])
        self.assertEqual(10, out["result"])
        with self.assertRaises(kb.KernelBridgeError) as ctx:
            kb.call("double", {"value": 5}, lambda p: p["value"] * 2, binary=str(self.bin),
                    backend="shadow", strict_shadow=True)
        self.assertEqual("SHADOW_MISMATCH", ctx.exception.code)

    def test_binary_missing_fallback(self):
        out = kb.call("double", {"value": 2}, lambda p: p["value"] * 2,
                      binary=str(self.bin.parent / "missing"), backend="shadow")
        self.assertEqual(4, out["result"])
        self.assertEqual("FALLBACK", out["status"])
        self.assertEqual("BINARY_MISSING", out["fallback_reason"])

    def test_timeout_fallback(self):
        self._write_fake('time.sleep(0.3)\nvalue = 1\n')
        out = kb.call("double", {"value": 2}, lambda p: p["value"] * 2,
                      binary=str(self.bin), backend="shadow", timeout=0.05)
        self.assertEqual("FALLBACK", out["status"])
        self.assertEqual("TIMEOUT", out["fallback_reason"])


if __name__ == "__main__":
    unittest.main()
