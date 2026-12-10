import io
import json
import unittest
from pathlib import Path

from ceox.build import build_view, write_outputs
from ceox.fetch import build_snapshot, summarize_posts
from ceox.site import write_site


class _Resp:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode()

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FetchTests(unittest.TestCase):
    def test_summarize_excludes_replies_from_weekly(self):
        posts = [
            {"id": "1", "created_at": "2026-12-01T00:00:00Z", "text": "hello", "kind": "original", "ir": False},
            {"id": "2", "created_at": "2026-12-02T00:00:00Z", "text": "qt", "kind": "quote", "ir": False},
            {"id": "3", "created_at": "2026-12-03T00:00:00Z", "text": "reply", "kind": "reply", "ir": False},
            {"id": "4", "created_at": "2026-12-04T00:00:00Z", "text": "Q3 earnings: revenue grew", "kind": "original", "ir": True, "ir_reasons": ["ir_keywords"]},
        ]
        summary = summarize_posts(posts, incomplete=False, window_days=90)
        self.assertEqual(summary["original_posts"], 2)
        self.assertEqual(summary["quote_posts"], 1)
        self.assertEqual(summary["reply_posts"], 1)
        self.assertAlmostEqual(summary["weekly_avg"], 3 * 7 / 90, places=4)
        self.assertTrue(summary["ir_linked"])

    def test_repost_alone_does_not_count_as_ir(self):
        posts = [
            {"id": "1", "created_at": "2026-12-01T00:00:00Z", "text": "Q3 earnings: revenue grew", "kind": "repost", "ir": True},
            {"id": "2", "created_at": "2026-12-02T00:00:00Z", "text": "hello", "kind": "original", "ir": False},
        ]
        summary = summarize_posts(posts, incomplete=False, window_days=90)
        self.assertFalse(summary["ir_linked"])
        self.assertEqual(summary["repost_posts"], 1)

    def test_build_snapshot_from_fixture_api(self):
        def opener(req, timeout=40):
            url = req.full_url
            if "/users/by" in url:
                return _Resp({
                    "data": [{
                        "id": "42",
                        "username": "AdaExample",
                        "name": "Ada Example",
                        "description": "CEO ExampleCo",
                        "verified": True,
                        "protected": False,
                        "public_metrics": {"followers_count": 250000, "following_count": 10, "tweet_count": 100},
                    }]
                })
            if "/tweets" in url:
                return _Resp({
                    "data": [{
                        "id": "99",
                        "text": "Quarterly results are out. Revenue grew.",
                        "created_at": "2026-12-01T00:00:00.000Z",
                        "referenced_tweets": [],
                    }],
                    "meta": {},
                })
            raise AssertionError(url)

        doc = build_snapshot(["AdaExample"], token="test-token", opener=opener)
        self.assertEqual(doc["schema_version"], 1)
        acc = doc["accounts"][0]
        self.assertEqual(acc["followers"], 250000)
        self.assertEqual(acc["original_posts"], 1)
        self.assertTrue(acc["ir_linked"])
        self.assertNotIn("test-token", json.dumps(doc))


def _screen(handle="AdaExample", followers=250000, weekly=2.0, ir=True):
    return {
        "list_name": "2026 Fortune 1000",
        "list_year": 2026,
        "list_source": "https://fortune.com/ranking/fortune500/2026",
        "collected_at": "2026-12-10T12:00:00+08:00",
        "notes": ["测试"],
        "companies": [{
            "rank": 1,
            "company": "ExampleCo",
            "ticker": "EX",
            "people": [{
                "ceo": "Ada Example",
                "handle": handle,
                "handle_url": f"https://x.com/{handle}",
                "followers": followers,
                "weekly_avg": weekly,
                "ir_linked": ir,
                "followers_collected_at": "2026-12-10T12:00:00+08:00",
                "original_posts": 20,
                "quote_posts": 6,
                "bio": "CEO",
            }],
        }],
    }


class BuildSiteTests(unittest.TestCase):
    def _write_snap(self, folder: Path, day: str, followers: int, posts: list):
        doc = {
            "schema_version": 1,
            "as_of": day,
            "collected_at": f"{day}T10:30:00+08:00",
            "source": "test",
            "window_days": 90,
            "accounts": [{
                "handle": "AdaExample",
                "followers": followers,
                "weekly_avg": 2.0,
                "ir_linked": True,
                "posts_incomplete": False,
                "original_posts": 20,
                "quote_posts": 6,
                "posts": posts,
            }],
        }
        (folder / f"{day}.json").write_text(json.dumps(doc), encoding="utf-8")

    def test_changes_and_site(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data" / "snapshots").mkdir(parents=True)
            (root / "config").mkdir()
            (root / "config" / "thresholds.json").write_text(json.dumps({
                "min_followers": 200000,
                "min_weekly_original_quote": 1.0,
                "borderline_follower_floor": 180000,
                "borderline_weekly_ratio": 0.75,
                "follower_jump_abs": 10000,
                "follower_jump_pct": 0.05,
            }), encoding="utf-8")
            (root / "data" / "screen.json").write_text(json.dumps(_screen()), encoding="utf-8")
            self._write_snap(root / "data" / "snapshots", "2026-12-09", 200000, [])
            self._write_snap(root / "data" / "snapshots", "2026-12-10", 230000, [{
                "id": "p1",
                "url": "https://x.com/AdaExample/status/p1",
                "created_at": "2026-12-10T01:00:00+08:00",
                "text": "Q3 earnings: revenue grew",
                "kind": "original",
                "ir": True,
            }])
            view = build_view(root)
            self.assertEqual(view["meta"]["qualifier_count"], 1)
            self.assertEqual(view["qualifiers"][0]["followers"], 230000)
            self.assertTrue(view["changes"]["has_previous"])
            self.assertEqual(len(view["changes"]["follower_jumps"]), 1)
            self.assertEqual(view["changes"]["follower_jumps"][0]["delta"], 30000)
            self.assertEqual(len(view["changes"]["new_ir_posts"]), 1)
            write_outputs(root)
            page = write_site(root)
            html = page.read_text(encoding="utf-8")
            self.assertIn("财富1000 CEO 的 X 账号跟踪", html)
            self.assertIn("data-volatile", html)
            self.assertIn("相对昨日", html)
            self.assertTrue((root / "docs" / "data" / "view.json").exists())
            self.assertNotIn("cdn", html.lower())


if __name__ == "__main__":
    unittest.main()
