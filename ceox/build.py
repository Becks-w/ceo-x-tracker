"""Merge the screen with daily snapshots into the files the site reads."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ceox.qualify import qualify_company, qualify_person
from ceox.snapshot import load_snapshot
from ceox.timeutil import fmt_sgt, iso_sgt, now_sgt

ROOT = Path(__file__).resolve().parent.parent


def repo_root() -> Path:
    return ROOT


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def list_snapshots(root: Path) -> list[Path]:
    folder = root / "data" / "snapshots"
    if not folder.is_dir():
        return []
    paths = [p for p in folder.glob("*.json") if p.is_file()]
    return sorted(paths, key=lambda p: p.stem)


def load_thresholds(root: Path) -> dict[str, Any]:
    path = root / "config" / "thresholds.json"
    if not path.exists():
        return {}
    return _read_json(path)


def _index_accounts(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for acc in snapshot.get("accounts") or []:
        out[acc["handle"].lower()] = acc
    return out


def _apply_account(person: dict[str, Any], acc: dict[str, Any], thresholds: dict[str, Any]) -> dict[str, Any]:
    """Overlay a snapshot account onto a screen person and recompute qualification."""
    merged = dict(person)
    for key in (
        "followers",
        "following",
        "statuses_count",
        "verified",
        "description",
        "name",
        "profile_url",
        "followers_collected_at",
        "posts_collected_at",
        "posts_incomplete",
        "original_posts",
        "quote_posts",
        "reply_posts",
        "repost_posts",
        "weekly_avg",
        "ir_linked",
        "user_id",
    ):
        if key in acc:
            merged[key] = acc[key]
    if acc.get("description") and not merged.get("bio"):
        merged["bio"] = acc["description"]
    if acc.get("profile_url"):
        merged["handle_url"] = acc["profile_url"]
    posts = acc.get("posts") or []
    merged["recent_posts"] = posts[:20]
    ir_posts = [p for p in posts if p.get("ir")]
    merged["ir_posts"] = ir_posts[:12]
    if acc.get("ir_linked") is None and ir_posts:
        merged["ir_linked"] = True
    verdict = qualify_person(merged, thresholds)
    merged.update(verdict)
    merged["metrics_source"] = "snapshot"
    return merged


def _history(snapshots: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    series: dict[str, list[dict[str, Any]]] = {}
    for snap in snapshots:
        as_of = snap.get("as_of")
        collected = snap.get("collected_at")
        for acc in snap.get("accounts") or []:
            handle = acc["handle"]
            point = {
                "as_of": as_of,
                "collected_at": collected,
                "followers": acc.get("followers"),
                "weekly_avg": acc.get("weekly_avg"),
                "original_posts": acc.get("original_posts"),
                "quote_posts": acc.get("quote_posts"),
                "ir_linked": acc.get("ir_linked"),
            }
            series.setdefault(handle.lower(), []).append(point)
    return series


def _post_ids(snapshot: dict[str, Any] | None) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    if not snapshot:
        return out
    for acc in snapshot.get("accounts") or []:
        ids = set()
        for post in acc.get("posts") or []:
            if post.get("ir") and post.get("id"):
                ids.add(post["id"])
        out[acc["handle"].lower()] = ids
    return out


def compute_changes(
    previous: dict[str, Any] | None,
    latest: dict[str, Any] | None,
    people_by_handle: dict[str, dict[str, Any]],
    thresholds: dict[str, Any],
) -> dict[str, Any]:
    """Diff two snapshots. People not in either stay out of the diff."""
    if latest is None or previous is None:
        return {
            "has_previous": False,
            "summary_zh": "首次快照，没有昨日可比数据。",
            "new_qualifiers": [],
            "dropoffs": [],
            "follower_jumps": [],
            "new_ir_posts": [],
        }
    prev_acc = _index_accounts(previous)
    new_acc = _index_accounts(latest)
    jump_abs = int(thresholds.get("follower_jump_abs") or 10_000)
    jump_pct = float(thresholds.get("follower_jump_pct") or 0.05)
    prev_ir = _post_ids(previous)
    new_qualifiers = []
    dropoffs = []
    jumps = []
    new_ir = []
    handles = set(prev_acc) | set(new_acc)
    for handle in sorted(handles):
        meta = people_by_handle.get(handle) or {"handle": handle, "ceo": None, "company": None, "ticker": None}
        before = prev_acc.get(handle)
        after = new_acc.get(handle)
        q_before = qualify_person(
            {
                "handle": handle,
                "followers": None if not before else before.get("followers"),
                "weekly_avg": None if not before else before.get("weekly_avg"),
                "ir_linked": None if not before else before.get("ir_linked"),
                "posts_incomplete": False if not before else before.get("posts_incomplete"),
            },
            thresholds,
        )["qualify"]
        q_after = qualify_person(
            {
                "handle": handle,
                "followers": None if not after else after.get("followers"),
                "weekly_avg": None if not after else after.get("weekly_avg"),
                "ir_linked": None if not after else after.get("ir_linked"),
                "posts_incomplete": False if not after else after.get("posts_incomplete"),
            },
            thresholds,
        )["qualify"]
        label = {
            "company": meta.get("company"),
            "ceo": meta.get("ceo"),
            "ticker": meta.get("ticker"),
            "handle": (after or before or {}).get("handle") or handle,
            "qualify_before": q_before,
            "qualify_after": q_after,
        }
        if q_after == "yes" and q_before != "yes":
            new_qualifiers.append(label)
        if q_before == "yes" and q_after != "yes":
            dropoffs.append(label)
        if before and after and before.get("followers") is not None and after.get("followers") is not None:
            delta = int(after["followers"]) - int(before["followers"])
            base = int(before["followers"]) or 1
            if abs(delta) >= jump_abs or abs(delta) / base >= jump_pct:
                jumps.append({
                    **label,
                    "followers_before": int(before["followers"]),
                    "followers_after": int(after["followers"]),
                    "delta": delta,
                })
        new_ids = set()
        for post in (after or {}).get("posts") or []:
            if post.get("ir") and post.get("id") and post["id"] not in prev_ir.get(handle, set()):
                new_ids.add(post["id"])
                new_ir.append({
                    "company": meta.get("company"),
                    "ceo": meta.get("ceo"),
                    "ticker": meta.get("ticker"),
                    "handle": label["handle"],
                    "id": post["id"],
                    "url": post.get("url"),
                    "created_at": post.get("created_at"),
                    "text": post.get("text"),
                })
    parts = []
    if new_qualifiers:
        parts.append(f"新达标 {len(new_qualifiers)}")
    if dropoffs:
        parts.append(f"掉出 {len(dropoffs)}")
    if jumps:
        parts.append(f"粉丝跳动 {len(jumps)}")
    if new_ir:
        parts.append(f"新 IR 帖 {len(new_ir)}")
    summary = "、".join(parts) if parts else "相对上一份快照，没有达标进退、粉丝跳动或新的 IR 帖。"
    return {
        "has_previous": True,
        "previous_as_of": previous.get("as_of"),
        "latest_as_of": latest.get("as_of"),
        "summary_zh": summary,
        "new_qualifiers": new_qualifiers,
        "dropoffs": dropoffs,
        "follower_jumps": jumps,
        "new_ir_posts": new_ir,
    }


def _people_index(companies: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for company in companies:
        for person in company.get("people") or []:
            handle = (person.get("handle") or "").strip()
            if not handle or handle.lower() == "none found":
                continue
            out[handle.lower()] = {
                "handle": handle,
                "ceo": person.get("ceo"),
                "company": company.get("company"),
                "ticker": company.get("ticker"),
                "rank": company.get("rank"),
            }
    return out


def build_view(root: Path | None = None) -> dict[str, Any]:
    root = root or repo_root()
    screen = _read_json(root / "data" / "screen.json")
    thresholds = load_thresholds(root)
    companies = screen["companies"]
    paths = list_snapshots(root)
    snapshots = [load_snapshot(p) for p in paths]
    history = _history(snapshots)
    latest = snapshots[-1] if snapshots else None
    previous = snapshots[-2] if len(snapshots) >= 2 else None
    latest_idx = _index_accounts(latest) if latest else {}

    built_companies = []
    for company in companies:
        people = []
        for person in company.get("people") or []:
            handle = (person.get("handle") or "").strip()
            acc = latest_idx.get(handle.lower()) if handle and handle.lower() != "none found" else None
            if acc:
                merged = _apply_account(person, acc, thresholds)
            else:
                merged = dict(person)
                verdict = qualify_person(merged, thresholds)
                merged.update(verdict)
                merged["metrics_source"] = person.get("metrics_source") or "screen"
            hkey = handle.lower() if handle else ""
            merged["follower_history"] = history.get(hkey, [])
            people.append(merged)
        row = dict(company)
        row["people"] = people
        row["qualify"] = qualify_company(people)
        row["near_miss"] = any(p.get("near_miss") for p in people)
        built_companies.append(row)

    people_by_handle = _people_index(built_companies)
    changes = compute_changes(previous, latest, people_by_handle, thresholds)
    qualifiers = []
    near = []
    for company in built_companies:
        for person in company["people"]:
            item = {
                "rank": company.get("rank"),
                "company": company.get("company"),
                "ticker": company.get("ticker"),
                "ceo": person.get("ceo"),
                "handle": person.get("handle"),
                "handle_url": person.get("handle_url"),
                "followers": person.get("followers"),
                "weekly_avg": person.get("weekly_avg"),
                "ir_linked": person.get("ir_linked"),
                "qualify": person.get("qualify"),
                "near_miss": person.get("near_miss"),
                "near_miss_reason": person.get("near_miss_reason"),
                "qualify_detail": person.get("qualify_detail"),
                "bio": person.get("bio") or person.get("description"),
                "followers_collected_at": person.get("followers_collected_at"),
                "posts_collected_at": person.get("posts_collected_at"),
                "original_posts": person.get("original_posts"),
                "quote_posts": person.get("quote_posts"),
                "ir_evidence": person.get("ir_evidence"),
                "follower_history": person.get("follower_history") or [],
                "recent_posts": person.get("recent_posts") or person.get("posts") or [],
                "verified": person.get("verified"),
            }
            if person.get("qualify") == "yes":
                qualifiers.append(item)
            if person.get("near_miss") or person.get("qualify") == "borderline":
                near.append(item)

    generated = now_sgt()
    meta = {
        "generated_at": iso_sgt(generated),
        "generated_at_sgt": fmt_sgt(generated),
        "list_name": screen.get("list_name"),
        "list_year": screen.get("list_year"),
        "list_source": screen.get("list_source"),
        "screen_collected_at": screen.get("collected_at"),
        "company_count": len(built_companies),
        "qualifier_count": len(qualifiers),
        "near_miss_count": len(near),
        "latest_snapshot": None if not latest else latest.get("as_of"),
        "latest_snapshot_collected_at": None if not latest else latest.get("collected_at"),
        "latest_snapshot_source": None if not latest else latest.get("source"),
        "snapshot_count": len(snapshots),
        "thresholds": thresholds,
    }
    return {
        "meta": meta,
        "changes": changes,
        "qualifiers": qualifiers,
        "near_misses": near,
        "companies": built_companies,
        "screen_notes": screen.get("notes") or [],
    }


def write_outputs(root: Path | None = None) -> dict[str, Any]:
    root = root or repo_root()
    view = build_view(root)
    _write_json(root / "data" / "view.json", view)
    _write_json(root / "data" / "meta.json", view["meta"])
    _write_json(root / "data" / "changes.json", view["changes"])
    docs_data = root / "docs" / "data"
    _write_json(docs_data / "view.json", view)
    _write_json(docs_data / "meta.json", view["meta"])
    return view
