"""`ovo.execution-usage/1` family helper refuses quantities that cannot be totaled."""
import unittest

from ovo_acceptance import execution_usage


def _record(**overrides):
    record = {
        "schema": execution_usage.EXECUTION_USAGE_SCHEMA,
        "product": "vidovo",
        "task_id": "t1",
        "duration_seconds": 12.0,
        "input_tokens": 10,
    }
    record.update(overrides)
    return record


class ExecutionUsageContractTest(unittest.TestCase):
    def test_clean_record_has_no_errors(self):
        self.assertEqual([], execution_usage.validate_execution_usage(_record()))

    def test_nan_and_infinity_are_errors(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=bad):
                errors = execution_usage.validate_execution_usage(_record(duration_seconds=bad))
                self.assertEqual(["duration_seconds must be a finite non-negative number"], errors)

    def test_nested_resource_quantities_are_finite_and_non_negative(self):
        for bad in (-1, float("nan"), float("inf"), True):
            with self.subTest(value=bad):
                errors = execution_usage.validate_execution_usage(_record(resources={"wall_seconds": bad}))
                self.assertIn("resources.wall_seconds must be a finite non-negative number", errors)

    def test_every_family_product_is_known(self):
        for product in ("askovo", "growovo", "verovo", "folovo", "vidovo", "resovo", "adovo"):
            self.assertIn(product, execution_usage.KNOWN_PRODUCTS)


if __name__ == "__main__":
    unittest.main()
