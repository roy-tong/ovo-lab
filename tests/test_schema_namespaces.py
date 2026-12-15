"""Product-local schema URIs cannot add new cross-namespace exceptions.

Vidovo has a legacy ``org.ovolab.vidovo.*`` family with thousands of references;
renaming it is a separate migration. This guard freezes that exact set so new
product-local schemas use the product prefix.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo")
# The exact legacy Vidovo exceptions; do not add to this list.
LEGACY_ORG_VIDOVO = {
    "org.ovolab.vidovo.benchmark-suite/2",
    "org.ovolab.vidovo.business-result/1",
    "org.ovolab.vidovo.cache-entry/2",
    "org.ovolab.vidovo.candidate-quality/1",
    "org.ovolab.vidovo.candidate-shot/2",
    "org.ovolab.vidovo.composition-qa/1",
    "org.ovolab.vidovo.confirmation/1",
    "org.ovolab.vidovo.critic-calibration/1",
    "org.ovolab.vidovo.crop-recipe/2",
    "org.ovolab.vidovo.cross-asset-event-graph/1",
    "org.ovolab.vidovo.delivery-qc/1",
    "org.ovolab.vidovo.director-sequence-plan/2",
    "org.ovolab.vidovo.discovery-pool/1",
    "org.ovolab.vidovo.dual-engine-proof/1",
    "org.ovolab.vidovo.edit-intent/2",
    "org.ovolab.vidovo.editorial-benchmark-report/1",
    "org.ovolab.vidovo.editorial-benchmark/1",
    "org.ovolab.vidovo.editorial-input/1",
    "org.ovolab.vidovo.event-descriptor/2",
    "org.ovolab.vidovo.event-graph/1",
    "org.ovolab.vidovo.external-gates/1",
    "org.ovolab.vidovo.failure-receipt/1",
    "org.ovolab.vidovo.format-matrix/1",
    "org.ovolab.vidovo.gold-annotation/2",
    "org.ovolab.vidovo.gold-review-bridge/1",
    "org.ovolab.vidovo.highlight-calibration/1",
    "org.ovolab.vidovo.highlight-correction/1",
    "org.ovolab.vidovo.highlight-descriptor/2",
    "org.ovolab.vidovo.highlight-metrics/1",
    "org.ovolab.vidovo.highlight-reference/1",
    "org.ovolab.vidovo.highlight-review/1",
    "org.ovolab.vidovo.highlight-writeback/1",
    "org.ovolab.vidovo.incremental-render-dag/1",
    "org.ovolab.vidovo.input-inspection/1",
    "org.ovolab.vidovo.keyframe-validation/1",
    "org.ovolab.vidovo.media-segment-plan/1",
    "org.ovolab.vidovo.mixed-render-delivery/1",
    "org.ovolab.vidovo.motion-critic/1",
    "org.ovolab.vidovo.output-review/1",
    "org.ovolab.vidovo.panoramic-highlight/1",
    "org.ovolab.vidovo.perceptual-qa/1",
    "org.ovolab.vidovo.planar-candidates/1",
    "org.ovolab.vidovo.planar-critic/1",
    "org.ovolab.vidovo.planar-highlight-document/1",
    "org.ovolab.vidovo.planar-highlight-set/1",
    "org.ovolab.vidovo.planar-render-delivery/1",
    "org.ovolab.vidovo.planar-render-plan/2",
    "org.ovolab.vidovo.planar-shots/1",
    "org.ovolab.vidovo.planar-understanding/1",
    "org.ovolab.vidovo.preferences/1",
    "org.ovolab.vidovo.projection-eval-report/2",
    "org.ovolab.vidovo.projection-routing/2",
    "org.ovolab.vidovo.proxy-batch/1",
    "org.ovolab.vidovo.proxy-plan/1",
    "org.ovolab.vidovo.proxy-receipt/1",
    "org.ovolab.vidovo.quaternion-trajectory/2",
    "org.ovolab.vidovo.release-readiness/2",
    "org.ovolab.vidovo.render-cache/1",
    "org.ovolab.vidovo.render-results/1",
    "org.ovolab.vidovo.resource-estimate/1",
    "org.ovolab.vidovo.safe-area-guides/1",
    "org.ovolab.vidovo.scene-graph/1",
    "org.ovolab.vidovo.segment-checkpoint/1",
    "org.ovolab.vidovo.segment-decode-report/1",
    "org.ovolab.vidovo.segment-resume/1",
    "org.ovolab.vidovo.semantic-preflight/1",
    "org.ovolab.vidovo.sequence-consistency/1",
    "org.ovolab.vidovo.sequence-plan/1",
    "org.ovolab.vidovo.shot-critic-set/1",
    "org.ovolab.vidovo.shot-critic/1",
    "org.ovolab.vidovo.shot-plan-journal/1",
    "org.ovolab.vidovo.shot-plan-set/1",
    "org.ovolab.vidovo.shot-plan/2",
    "org.ovolab.vidovo.spatial-critic/2",
    "org.ovolab.vidovo.spatial-graph/1",
    "org.ovolab.vidovo.spatial-render-delivery/1",
    "org.ovolab.vidovo.spatial-render-plan/2",
    "org.ovolab.vidovo.stage-cache-stats/1",
    "org.ovolab.vidovo.stage-cache/1",
    "org.ovolab.vidovo.stage-trace-view/1",
    "org.ovolab.vidovo.stage-trace/1",
    "org.ovolab.vidovo.subject-completeness/1",
    "org.ovolab.vidovo.transform-trajectory/2",
    "org.ovolab.vidovo.translation-receipt-summary/1",
    "org.ovolab.vidovo.viewpoint-recipe/2",
    "org.ovolab.vidovo.viewport-evidence/1",
    "org.ovolab.vidovo.vlm-pre-edit/1",
}


class SchemaNamespaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads(
            (ROOT / "contracts" / "family-schemas.json").read_text(encoding="utf-8"))
        cls.schemas = cls.document["schemas"]

    def test_product_owned_schemas_use_the_product_prefix(self):
        violations = []
        for uri, row in self.schemas.items():
            if row.get("status") != "product-local":
                continue
            owner = str(row.get("owner") or "")
            if owner in PRODUCTS and not uri.startswith(owner + "."):
                violations.append("%s is owned by %s but does not start with %s."
                                  % (uri, owner, owner))
        self.assertEqual([], violations, "\n".join(violations))

    def test_vidovo_org_exceptions_are_frozen(self):
        current = {uri for uri in self.schemas
                   if uri.startswith("org.ovolab.vidovo.")}
        self.assertEqual(LEGACY_ORG_VIDOVO, current,
                         "new org.ovolab.vidovo.* schemas need a vidovo.* name")
        for uri in current:
            self.assertEqual("product-local", self.schemas[uri].get("status"), uri)

    def test_new_org_namespaces_are_not_registered(self):
        offenders = [uri for uri, row in self.schemas.items()
                     if uri.startswith("org.") and uri not in LEGACY_ORG_VIDOVO]
        self.assertEqual([], offenders,
                         "org.* is not a product namespace; use <product>.*")


if __name__ == "__main__":
    unittest.main()
