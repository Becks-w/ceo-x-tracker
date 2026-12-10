"""Daily snapshot schema (data/snapshots/YYYY-MM-DD.json).

Another agent can push a file of this shape. `validate_snapshot` is the
contract: build refuses a file that does not match.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
_KINDS = {"original", "quote", "reply", "repost"}


class SnapshotError(ValueError):
    pass


def validate_snapshot(doc: dict[str, Any], filename_date: str | None = None) -> None:
    if not isinstance(doc, dict):
        raise SnapshotError("snapshot root must be an object")
    if doc.get("schema_version") != SCHEMA_VERSION:
        raise SnapshotError(f"schema_version must be {SCHEMA_VERSION}")
    as_of = doc.get("as_of")
    if not isinstance(as_of, str) or not _DATE_RE.match(as_of):
        raise SnapshotError("as_of must be YYYY-MM-DD (Singapore date of the snapshot)")
    if filename_date and as_of != filename_date:
        raise SnapshotError(f"as_of {as_of} does not match filename date {filename_date}")
    if not isinstance(doc.get("collected_at"), str) or not doc["collected_at"]:
        raise SnapshotError("collected_at must be an ISO-8601 timestamp string")
    source = doc.get("source")
    if not isinstance(source, str) or not source:
        raise SnapshotError("source must name where the numbers came from")
    accounts = doc.get("accounts")
    if not isinstance(accounts, list):
        raise SnapshotError("accounts must be a list")
    seen: set[str] = set()
    for i, acc in enumerate(accounts):
        if not isinstance(acc, dict):
            raise SnapshotError(f"accounts[{i}] must be an object")
        handle = acc.get("handle")
        if not isinstance(handle, str) or not _HANDLE_RE.match(handle):
            raise SnapshotError(f"accounts[{i}].handle must be an X handle without @")
        key = handle.lower()
        if key in seen:
            raise SnapshotError(f"duplicate handle {handle}")
        seen.add(key)
        followers = acc.get("followers")
        if followers is not None and (not isinstance(followers, int) or isinstance(followers, bool) or followers < 0):
            raise SnapshotError(f"accounts[{i}].followers must be a non-negative integer or null")
        weekly = acc.get("weekly_avg")
        if weekly is not None and isinstance(weekly, bool) or (
            weekly is not None and not isinstance(weekly, (int, float))
        ):
            raise SnapshotError(f"accounts[{i}].weekly_avg must be a number or null")
        ir = acc.get("ir_linked")
        if ir is not None and not isinstance(ir, bool):
            raise SnapshotError(f"accounts[{i}].ir_linked must be true, false, or null")
        posts = acc.get("posts")
        if posts is None:
            continue
        if not isinstance(posts, list):
            raise SnapshotError(f"accounts[{i}].posts must be a list or omitted")
        for j, post in enumerate(posts):
            if not isinstance(post, dict):
                raise SnapshotError(f"accounts[{i}].posts[{j}] must be an object")
            if not isinstance(post.get("id"), str) or not post["id"]:
                raise SnapshotError(f"accounts[{i}].posts[{j}].id is required")
            if not isinstance(post.get("created_at"), str):
                raise SnapshotError(f"accounts[{i}].posts[{j}].created_at is required")
            if not isinstance(post.get("text"), str):
                raise SnapshotError(f"accounts[{i}].posts[{j}].text is required")
            kind = post.get("kind")
            if kind not in _KINDS:
                raise SnapshotError(
                    f"accounts[{i}].posts[{j}].kind must be one of {sorted(_KINDS)}"
                )
            if "ir" in post and not isinstance(post["ir"], bool):
                raise SnapshotError(f"accounts[{i}].posts[{j}].ir must be a boolean")


def load_snapshot(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    stem = path.stem
    filename_date = stem if _DATE_RE.match(stem) else None
    validate_snapshot(doc, filename_date)
    return doc


def example_snapshot() -> dict[str, Any]:
    """A minimal valid document, used by tests and SPEC illustrations."""
    return {
        "schema_version": 1,
        "as_of": "2026-12-10",
        "collected_at": "2026-12-10T18:30:00+08:00",
        "source": "x-api",
        "source_note": "Optional free-text note. Do not put tokens here.",
        "window_days": 90,
        "window_start": "2026-09-11",
        "window_end": "2026-12-10",
        "accounts": [
            {
                "handle": "George_Kurtz",
                "user_id": "9674292",
                "name": "George Kurtz",
                "description": "President & CEO CrowdStrike",
                "verified": True,
                "followers": 238576,
                "following": 469,
                "statuses_count": 1779,
                "profile_url": "https://x.com/George_Kurtz",
                "followers_collected_at": "2026-12-10T18:30:00+08:00",
                "posts_collected_at": "2026-12-10T18:31:00+08:00",
                "posts_incomplete": False,
                "original_posts": 12,
                "quote_posts": 2,
                "reply_posts": 1,
                "repost_posts": 0,
                "weekly_avg": 1.09,
                "ir_linked": True,
                "posts": [
                    {
                        "id": "2128145454722384305",
                        "url": "https://x.com/George_Kurtz/status/2128145454722384305",
                        "created_at": "2026-12-02T10:00:00+08:00",
                        "text": "Q3 earnings: revenue grew. Full commentary on the investor site.",
                        "kind": "original",
                        "ir": True,
                        "ir_reasons": ["ir_keywords"],
                    }
                ],
            }
        ],
    }
