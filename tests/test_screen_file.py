"""Structural checks on the committed Fortune 1000 screen. No network."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCREEN = ROOT / "data" / "screen.json"


class ScreenFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(SCREEN.read_text(encoding="utf-8"))

    def test_covers_one_thousand_companies(self):
        companies = self.doc["companies"]
        self.assertEqual(len(companies), 1000)
        self.assertEqual(self.doc["company_count"], 1000)
        self.assertIn("2026", self.doc["list_name"])
        self.assertTrue(self.doc["collected_at"].endswith("+08:00"))
        ranks = [c["rank"] for c in companies]
        self.assertEqual(min(ranks), 1)
        self.assertEqual(max(ranks), 1000)
        # Three published ties omit 161, 351 and 786.
        self.assertEqual(sorted(set(ranks)), sorted(set(range(1, 1001)) - {161, 351, 786}))

    def test_every_row_has_a_real_measurement_or_an_explicit_gap(self):
        bad_handles = {"larryfink", "lipbutan", "tedsarandos", "authordanbrown", "mikewirth"}
        for company in self.doc["companies"]:
            self.assertTrue(company.get("company"))
            self.assertTrue(company.get("people"))
            for person in company["people"]:
                handle = person.get("handle")
                self.assertTrue(handle)
                if handle != "none found":
                    self.assertRegex(handle, r"^[A-Za-z0-9_]{1,15}$")
                    self.assertNotIn(handle.lower(), bad_handles)
                followers = person.get("followers")
                self.assertTrue(followers is None or type(followers) is int)
                self.assertIn(person.get("qualify"), {"yes", "no", "borderline", "unknown"})
                if person.get("qualify") == "yes":
                    self.assertIsInstance(followers, int)
                    self.assertGreater(followers, 200_000)

    def test_reference_account_qualifies_on_measured_numbers(self):
        found = None
        for company in self.doc["companies"]:
            for person in company["people"]:
                if person.get("handle") == "George_Kurtz":
                    found = (company, person)
        self.assertIsNotNone(found)
        company, person = found
        self.assertEqual(company["company"], "CrowdStrike Holdings")
        self.assertEqual(person["qualify"], "yes")
        self.assertGreater(person["followers"], 200_000)
        self.assertGreaterEqual(person["weekly_avg"], 1)

    def test_known_current_ceo_overrides_are_recorded(self):
        by_company = {c["company"]: c for c in self.doc["companies"]}
        apple = by_company["Apple"]["people"][0]
        self.assertEqual(apple["ceo"], "John Ternus")
        self.assertEqual(apple["handle"], "johnternus")
        nvidia = by_company["Nvidia"]["people"][0]
        self.assertEqual(nvidia["ceo"], "Jensen Huang")
        self.assertEqual(nvidia["handle"], "JensenHuang")
        self.assertIsInstance(nvidia["followers"], int)
        self.assertIsNone(nvidia["weekly_avg"])
        self.assertEqual(nvidia["qualify"], "unknown")
