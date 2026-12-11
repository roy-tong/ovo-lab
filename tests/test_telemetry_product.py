"""Unit tests for shared fail-soft product telemetry emitter factory (T2-2)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ovo_telemetry import product  # noqa: E402


class ProductTelemetryFactoryTest(unittest.TestCase):
    def test_respects_opt_out_env_vars(self):
        emit = product.make_product_emitter("folovo", version="0.20.1")
        with mock.patch.dict(os.environ, {"FOLOVO_TELEMETRY_OFF": "1"}):
            self.assertFalse(emit("capability.completed"))
        with mock.patch.dict(os.environ, {"OVO_TELEMETRY_OFF": "1"}):
            self.assertFalse(emit("capability.completed"))

    def test_fails_soft_when_client_raises(self):
        emit = product.make_product_emitter("askovo", version="1.0.0")
        with mock.patch.object(product._client, "emit_event", side_effect=RuntimeError("boom"), create=True):
            self.assertFalse(emit("capability.completed"))


if __name__ == "__main__":
    unittest.main()
