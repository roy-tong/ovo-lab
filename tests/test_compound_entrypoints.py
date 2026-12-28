from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest import SkipTest, TestCase

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = Path(os.environ.get("OVO_FAMILY_ROOT") or REPO_ROOT.parent).absolute()


def _ensure_path(rel: str, alt: str = "") -> None:
    for base in (WORKTREE_ROOT, REPO_ROOT):
        for cand in (rel, alt):
            if not cand:
                continue
            p = base / cand
            if p.is_dir():
                s = str(p)
                if s not in sys.path:
                    sys.path.insert(0, s)
                return
    raise SkipTest(f"sibling repository {rel} is not checked out in standalone ovo-lab")


class CompoundEntrypointsTest(TestCase):
    def test_verovo_run_close(self) -> None:
        _ensure_path("Verovo/代码仓库/healthcheck", "Verovo/healthcheck")
        from verovo_healthcheck.run_close import run_close

        res = run_close(
            charges=[
                {"amount": "100.00", "currency": "USD", "description": "api usage"},
                {"amount": "20.00", "currency": "USD", "description": "provider retry", "provider_error": True, "legitimate_retry": False},
                {"amount": "5.00", "currency": "USD", "description": "manual retry note"},
            ],
            tax_rate="0.1",
            payments=[{"amount": "50.00", "currency": "USD"}],
            seat_rows=[{"idle_seats": 2, "duplicate_seats": 1, "seat_price_month": "30.00", "currency": "USD"}],
        )
        self.assertEqual(res["status"], "PASS_WITH_GAP")
        self.assertEqual(res["billed_excl_tax"], "125.00")
        self.assertEqual(res["retry_excess_excl_tax"], "20.00")
        self.assertEqual(res["pending_retry_excl_tax"], "5.00")
        self.assertEqual(res["adjusted_excl_tax"], "105.00")
        self.assertEqual(res["adjusted_incl_tax"], "115.50")
        self.assertEqual(res["balance_due_incl_tax"], "65.50")
        self.assertEqual(res["seat_overlap_bounds"]["savings_lower_bound"], "60.00")
        self.assertEqual(res["seat_overlap_bounds"]["savings_upper_bound"], "90.00")

        # Mixed currencies must NEVER be summed together.
        mixed = run_close(
            charges=[
                {"amount": "100.00", "currency": "USD"},
                {"amount": "100.00", "currency": "EUR"},
            ]
        )
        self.assertEqual(mixed["status"], "FAIL")
        self.assertEqual(mixed["error"], "MIXED_CURRENCIES")
        self.assertEqual(set(mixed["by_currency"].keys()), {"USD", "EUR"})

    def test_adovo_run_audit(self) -> None:
        _ensure_path("Adovo")
        from adovo.run_audit import run_audit

        res = run_audit(
            rows=[
                {"channel": "meta", "spend": 100.0, "platform_revenue": 400.0, "platform_conversions": 8, "pixel_ok": True, "capi_ok": False, "in_stock": True},
                {"channel": "google", "spend": 50.0, "platform_revenue": 0.0, "platform_conversions": 0, "in_stock": False},
            ],
            verified_orders=[{"net_revenue": 200.0}],
        )
        self.assertFalse(res["write_executed"])
        self.assertEqual(res["platform_inflation_ratio"], 2.0)
        codes = {f["code"] for f in res["findings"]}
        self.assertIn("TRACKING_GAP", codes)
        self.assertIn("OUT_OF_STOCK_SPEND", codes)

    def test_askovo_deliver_study(self) -> None:
        _ensure_path("Askovo")
        from askovo.deliver_study import deliver_study

        with tempfile.TemporaryDirectory() as tmp:
            res = deliver_study(
                study_id="s-1",
                title="Test Study",
                signals=[{"id": "sig-1"}],
                citations=["cit-1"],
                findings=[{"statement": "Real pain", "evidence_refs": ["sig-1", "missing-99"]}],
                out_dir=Path(tmp),
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse(res["formal_ready"])
            self.assertEqual(res["missing_citations"], ["missing-99"])
            self.assertTrue((Path(tmp) / "brief.md").is_file())

    def test_resovo_deliver_pack(self) -> None:
        _ensure_path("Resovo")
        from resovo.deliver_pack import deliver_pack

        with tempfile.TemporaryDirectory() as tmp:
            res = deliver_pack(
                pack_id="p-1",
                title="Checkpoint",
                claims=[{"id": "c-1", "text": "Lemma 1", "status": "UNPROVEN"}],
                schema_version="both",
                out_dir=Path(tmp),
            )
            self.assertEqual(res["files"], ["pack-v1.json", "pack-v2.json"])
            self.assertTrue((Path(tmp) / "pack-v1.json").is_file())
            self.assertTrue((Path(tmp) / "pack-v2.json").is_file())

    def test_growovo_preflight_pack(self) -> None:
        _ensure_path("Growovo/代码仓库/Growovo", "Growovo")
        from core.domains.misc.preflight_pack import preflight_pack

        res = preflight_pack(
            channel="x",
            actions=[
                {"id": "a1", "text": "hello"},
                {"id": "a2", "text": "dup"},
                {"id": "a3", "text": "   "},
                {"id": "a4", "text": "suppressed"},
                {"id": "a5", "text": "over cap"},
            ],
            already_done_ids=["a2"],
            suppressed_ids=["a4"],
            wave_target=1,
        )
        self.assertTrue(res["dry"])
        self.assertFalse(res["live_executed"])
        self.assertEqual(res["ready_count"], 1)
        self.assertEqual({r["reason"] for r in res["skipped"]}, {"already_done", "text_empty", "suppressed", "wave_target_met"})

    def test_folovo_compile_pack(self) -> None:
        _ensure_path("Folovo")
        from folovo.compile_pack import compile_pack

        res = compile_pack(
            prompt="不要做 PPT，只改一下这段话",
            draft_text="原稿文本参考 https://blocked.invalid/secret",
            sources=[{"url": "https://docs.example.com/a"}, {"url": "https://evil.invalid/b"}],
            allowed_domains=["example.com"],
        )
        self.assertEqual(res["intent"], "polish")
        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["formal_ready"])
        self.assertEqual(len(res["accepted_sources"]), 1)
        self.assertEqual(len(res["rejected_sources"]), 1)
        self.assertEqual(len(res["rejected_body_urls"]), 1)

    def test_vidovo_auto_cut(self) -> None:
        _ensure_path("Vidovo/uep/src")
        from uep.auto_cut import build_auto_cut_plan

        res = build_auto_cut_plan(
            candidates=[
                {"id": "seg-1", "start_s": 0.0, "end_s": 5.0, "hfov_deg": 180.0},
                {"id": "seg-2", "start_s": 5.0, "end_s": 8.0, "hfov_deg": 80.0},
                {"id": "seg-3", "start_s": 9.0, "end_s": 9.0, "hfov_deg": 80.0},
            ],
            reject_ids=["seg-2"],
        )
        self.assertFalse(res["render_executed"])
        self.assertEqual(res["kept_count"], 1)
        self.assertEqual(res["kept"][0]["hfov_deg"], 120.0)
        self.assertEqual(res["kept"][0]["hfov_clamped_from"], 180.0)
        self.assertEqual({r["reason"] for r in res["dropped"]}, {"in_reject_list", "invalid_duration"})
