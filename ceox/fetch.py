"""Fetch follower counts and recent posts from the X API v2.

Runs only when X_BEARER_TOKEN is set. Without the token this module does
not invent numbers and does not write a snapshot.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable

from ceox.ir import ir_reasons
from ceox.qualify import weekly_average
from ceox.snapshot import SCHEMA_VERSION, validate_snapshot
from ceox.timeutil import iso_sgt, now_utc, sgt_date, to_sgt

API = "https://api.x.com/2"
WINDOW_DAYS = 90
Opener = Callable[..., Any]


class FetchError(RuntimeError):
    pass


def _request(url: str, token: str, opener: Opener) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "ceo-x-tracker",
            "Accept": "application/json",
        },
    )
    try:
        with opener(req, timeout=40) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        if exc.code in (401, 403):
            raise FetchError(f"X API rejected the bearer token (HTTP {exc.code}).") from None
        raise FetchError(f"X API HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise FetchError(f"X API network error: {exc.reason}") from None
    return json.loads(body)


def _chunks(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def fetch_users(handles: list[str], token: str, opener: Opener = urllib.request.urlopen) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for batch in _chunks(handles, 100):
        query = urllib.parse.urlencode(
            {
                "usernames": ",".join(batch),
                "user.fields": "public_metrics,description,verified,created_at,protected,name,username",
            }
        )
        doc = _request(f"{API}/users/by?{query}", token, opener)
        for user in doc.get("data") or []:
            metrics = user.get("public_metrics") or {}
            found[user["username"].lower()] = {
                "handle": user["username"],
                "user_id": user.get("id"),
                "name": user.get("name"),
                "description": user.get("description") or "",
                "verified": bool(user.get("verified")),
                "protected": bool(user.get("protected")),
                "followers": metrics.get("followers_count"),
                "following": metrics.get("following_count"),
                "statuses_count": metrics.get("tweet_count"),
                "profile_url": f"https://x.com/{user['username']}",
            }
        for err in doc.get("errors") or []:
            # A missing username is data, not a fatal error.
            value = (err.get("value") or "").lower()
            if value:
                found.setdefault(value, {"handle": err.get("value"), "missing": True, "error": err.get("detail")})
    return found


def _kind(tweet: dict[str, Any]) -> str:
    refs = tweet.get("referenced_tweets") or []
    types = {r.get("type") for r in refs}
    if "retweeted" in types:
        return "repost"
    if "quoted" in types:
        return "quote"
    if "replied_to" in types:
        return "reply"
    return "original"


def _tweet_text(tweet: dict[str, Any]) -> str:
    note = ((tweet.get("note_tweet") or {}).get("text")) if isinstance(tweet.get("note_tweet"), dict) else None
    return note or tweet.get("text") or ""


def fetch_posts(
    user_id: str,
    token: str,
    opener: Opener = urllib.request.urlopen,
    window_days: int = WINDOW_DAYS,
    max_pages: int = 10,
) -> tuple[list[dict[str, Any]], bool]:
    start = now_utc() - timedelta(days=window_days)
    start_s = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    posts: list[dict[str, Any]] = []
    token_page = None
    incomplete = False
    for page_i in range(max_pages):
        params = {
            "max_results": "100",
            "start_time": start_s,
            "tweet.fields": "created_at,public_metrics,referenced_tweets,text,note_tweet,entities",
            "exclude": "retweets",
        }
        if token_page:
            params["pagination_token"] = token_page
        url = f"{API}/users/{urllib.parse.quote(user_id)}/tweets?{urllib.parse.urlencode(params)}"
        doc = _request(url, token, opener)
        for tweet in doc.get("data") or []:
            text = _tweet_text(tweet)
            kind = _kind(tweet)
            reasons = ir_reasons(text)
            posts.append(
                {
                    "id": tweet.get("id"),
                    "url": f"https://x.com/i/status/{tweet.get('id')}",
                    "created_at": tweet.get("created_at"),
                    "text": text,
                    "kind": kind,
                    "ir": bool(reasons),
                    "ir_reasons": reasons,
                }
            )
        token_page = (doc.get("meta") or {}).get("next_token")
        if not token_page:
            break
        if page_i == max_pages - 1:
            incomplete = True
        time.sleep(0.2)
    return posts, incomplete


def summarize_posts(posts: list[dict[str, Any]], incomplete: bool, window_days: int = WINDOW_DAYS) -> dict[str, Any]:
    counts = {"original": 0, "quote": 0, "reply": 0, "repost": 0}
    for post in posts:
        kind = post.get("kind")
        if kind in counts:
            counts[kind] += 1
    ir_linked: bool | None
    if not posts and incomplete:
        ir_linked = None
    else:
        # Reposts are someone else's text. They do not, by themselves, show that
        # this account posts earnings or that the company IR account links to it.
        ir_linked = any(p.get("ir") for p in posts if p.get("kind") in {"original", "quote", "reply"})
    weekly = weekly_average(counts["original"], counts["quote"], window_days)
    # Keep the payload bounded: IR posts first, then the newest originals/quotes.
    ranked = sorted(posts, key=lambda p: (not p.get("ir"), p.get("created_at") or ""), reverse=False)
    # sort key above is awkward; do an explicit sort
    ranked = sorted(posts, key=lambda p: p.get("created_at") or "", reverse=True)
    ir_first = [p for p in ranked if p.get("ir")]
    rest = [p for p in ranked if not p.get("ir")]
    kept = (ir_first + rest)[:40]
    return {
        "original_posts": counts["original"],
        "quote_posts": counts["quote"],
        "reply_posts": counts["reply"],
        "repost_posts": counts["repost"],
        "weekly_avg": None if weekly is None else round(weekly, 4),
        "ir_linked": ir_linked,
        "posts_incomplete": incomplete,
        "posts": kept,
    }


def build_snapshot(handles: list[str], token: str, opener: Opener = urllib.request.urlopen) -> dict[str, Any]:
    collected = iso_sgt()
    users = fetch_users(handles, token, opener)
    accounts = []
    end = to_sgt(now_utc())
    start = end - timedelta(days=WINDOW_DAYS)
    for handle in handles:
        user = users.get(handle.lower())
        if not user or user.get("missing"):
            accounts.append(
                {
                    "handle": handle,
                    "followers": None,
                    "weekly_avg": None,
                    "ir_linked": None,
                    "posts_incomplete": True,
                    "error": None if not user else user.get("error") or "user not found",
                    "followers_collected_at": collected,
                    "posts": [],
                }
            )
            continue
        row = dict(user)
        row["followers_collected_at"] = collected
        if user.get("protected") or not user.get("user_id"):
            row.update(
                {
                    "weekly_avg": None,
                    "ir_linked": None,
                    "posts_incomplete": True,
                    "posts_collected_at": collected,
                    "posts": [],
                    "original_posts": None,
                    "quote_posts": None,
                }
            )
        else:
            posts, incomplete = fetch_posts(user["user_id"], token, opener)
            row.update(summarize_posts(posts, incomplete))
            row["posts_collected_at"] = iso_sgt()
        accounts.append(row)
    doc = {
        "schema_version": SCHEMA_VERSION,
        "as_of": sgt_date(),
        "collected_at": collected,
        "source": "x-api",
        "source_note": "X API v2 users/by + users/:id/tweets. exclude=retweets. Counts are original and quote posts inside the window; replies are stored but not in weekly_avg.",
        "window_days": WINDOW_DAYS,
        "window_start": start.strftime("%Y-%m-%d"),
        "window_end": end.strftime("%Y-%m-%d"),
        "accounts": accounts,
    }
    validate_snapshot(doc, doc["as_of"])
    return doc


def handles_from_universe(path: Path) -> list[str]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    handles = []
    for row in doc.get("accounts") or []:
        handle = (row.get("handle") or "").strip().lstrip("@")
        if handle and handle.lower() != "none found":
            handles.append(handle)
    # stable unique
    seen = set()
    out = []
    for h in handles:
        if h.lower() in seen:
            continue
        seen.add(h.lower())
        out.append(h)
    return out


def write_snapshot_if_token(root: Path, token: str | None = None, opener: Opener = urllib.request.urlopen) -> Path | None:
    token = token if token is not None else os.environ.get("X_BEARER_TOKEN") or ""
    token = token.strip()
    if not token:
        print("X_BEARER_TOKEN is not set; leaving snapshots untouched.")
        return None
    handles = handles_from_universe(root / "config" / "universe.json")
    if not handles:
        print("universe has no handles; nothing to fetch.")
        return None
    doc = build_snapshot(handles, token, opener)
    folder = root / "data" / "snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{doc['as_of']}.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path} accounts={len(doc['accounts'])}")
    return path
