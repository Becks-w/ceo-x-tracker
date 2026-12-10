import unittest

from ceox.qualify import qualify_company, qualify_person, weekly_average


class QualifyTests(unittest.TestCase):
    def test_weekly_average(self):
        # 13 original+quote posts / 90 days = 13 * 7 / 90
        self.assertAlmostEqual(weekly_average(10, 3, 90), 13 * 7 / 90)

    def test_yes_on_frequency(self):
        got = qualify_person({"handle": "George_Kurtz", "followers": 238576, "weekly_avg": 1.2, "ir_linked": False})
        self.assertEqual(got["qualify"], "yes")
        self.assertFalse(got["near_miss"])

    def test_yes_on_ir_even_if_quiet(self):
        got = qualify_person({"handle": "Ada", "followers": 250000, "weekly_avg": 0.2, "ir_linked": True})
        self.assertEqual(got["qualify"], "yes")

    def test_near_miss_quiet(self):
        got = qualify_person({"handle": "Ada", "followers": 900000, "weekly_avg": 0.1, "ir_linked": False})
        self.assertEqual(got["qualify"], "no")
        self.assertTrue(got["near_miss"])
        self.assertEqual(got["near_miss_reason"], "followers_ok_low_posts")

    def test_near_miss_small_account(self):
        got = qualify_person({"handle": "Ada", "followers": 50000, "weekly_avg": 3, "ir_linked": False})
        self.assertEqual(got["qualify"], "no")
        self.assertEqual(got["near_miss_reason"], "posting_ok_low_followers")

    def test_borderline_followers(self):
        got = qualify_person({"handle": "Ada", "followers": 190000, "weekly_avg": 2, "ir_linked": False})
        self.assertEqual(got["qualify"], "borderline")
        self.assertTrue(got["near_miss"])

    def test_incomplete_timeline_is_not_a_quiet_near_miss(self):
        got = qualify_person({
            "handle": "Ada",
            "followers": 900000,
            "weekly_avg": 0.2,
            "ir_linked": False,
            "posts_incomplete": True,
        })
        self.assertEqual(got["qualify"], "unknown")
        self.assertFalse(got["near_miss"])

    def test_unknown_when_quiet_metric_missing(self):
        got = qualify_person({"handle": "Ada", "followers": 500000, "weekly_avg": None, "ir_linked": None})
        self.assertEqual(got["qualify"], "unknown")
        self.assertFalse(got["near_miss"])

    def test_none_found(self):
        got = qualify_person({"handle": "none found", "followers": None, "weekly_avg": None, "ir_linked": None})
        self.assertEqual(got["qualify"], "no")

    def test_does_not_treat_missing_followers_as_zero(self):
        got = qualify_person({"handle": "Ada", "followers": None, "weekly_avg": 5, "ir_linked": True})
        self.assertEqual(got["qualify"], "unknown")

    def test_company_rank(self):
        self.assertEqual(qualify_company([{"qualify": "no"}, {"qualify": "yes"}]), "yes")
        self.assertEqual(qualify_company([{"qualify": "unknown"}, {"qualify": "borderline"}]), "borderline")
        self.assertEqual(qualify_company([{"qualify": "no"}, {"qualify": "unknown"}]), "unknown")


if __name__ == "__main__":
    unittest.main()
