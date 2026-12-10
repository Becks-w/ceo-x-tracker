import json
import unittest
from pathlib import Path

from ceox.ir import ir_reasons, is_ir_post
from ceox.snapshot import SnapshotError, example_snapshot, validate_snapshot


class IrTests(unittest.TestCase):
    def test_earnings_language(self):
        self.assertTrue(is_ir_post("Q3 earnings: revenue grew 20% this quarter."))
        self.assertIn("ir_keywords", ir_reasons("Join us for investor day next week."))

    def test_ordinary_post_is_not_ir(self):
        self.assertFalse(is_ir_post("Great to see the team in Scottsdale today."))
        self.assertEqual(ir_reasons("The sunset was nice."), [])

    def test_shareholders_alone_is_not_ir(self):
        self.assertFalse(is_ir_post("Warren was getting complaints from shareholders about hotel minimums."))

    def test_product_unveil_is_ir(self):
        self.assertTrue(is_ir_post("We’re excited to unveil DoorDash Air, our delivery drone."))

    def test_cashtag_needs_finance_word(self):
        self.assertFalse(is_ir_post("Nice chart $CRWD", "CRWD"))
        self.assertTrue(is_ir_post("$CRWD earnings call is tomorrow", "CRWD"))


class SnapshotTests(unittest.TestCase):
    def test_example_ok(self):
        validate_snapshot(example_snapshot(), "2026-12-10")

    def test_rejects_guessy_follower(self):
        doc = example_snapshot()
        doc["accounts"][0]["followers"] = "about 200k"
        with self.assertRaises(SnapshotError):
            validate_snapshot(doc, "2026-12-10")

    def test_date_must_match_filename(self):
        doc = example_snapshot()
        with self.assertRaises(SnapshotError):
            validate_snapshot(doc, "2026-12-11")

    def test_null_followers_allowed(self):
        doc = example_snapshot()
        doc["accounts"][0]["followers"] = None
        doc["accounts"][0]["weekly_avg"] = None
        doc["accounts"][0]["ir_linked"] = None
        validate_snapshot(doc, "2026-12-10")

    def test_roundtrip_file(self):
        import tempfile
        from ceox.snapshot import load_snapshot

        doc = example_snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "2026-12-10.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            loaded = load_snapshot(path)
            self.assertEqual(loaded["accounts"][0]["handle"], "George_Kurtz")


if __name__ == "__main__":
    unittest.main()
