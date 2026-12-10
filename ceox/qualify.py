"""Qualification rules for a current Fortune 1000 CEO's personal X account.

A person qualifies only when both are true:
  1. followers > min_followers (default 200_000)
  2. original + quote posts average at least min_weekly over the window,
     OR the account is tied to company IR/media (ir_linked is True).

Missing measurements stay null. They are never treated as zero.
"""

from __future__ import annotations

from typing import Any


DEFAULT_THRESHOLDS: dict[str, Any] = {
    "min_followers": 200_000,
    "min_weekly_original_quote": 1.0,
    "window_days": 90,
    "borderline_follower_floor": 180_000,
    "borderline_weekly_ratio": 0.75,
    "follower_jump_abs": 10_000,
    "follower_jump_pct": 0.05,
}


def weekly_average(original: int, quote: int, window_days: int) -> float | None:
    if window_days <= 0:
        return None
    return (original + quote) * 7.0 / window_days


def qualify_person(person: dict[str, Any], thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return qualify / near_miss fields for one CEO.

    Expected keys (missing -> unknown):
      followers: int | None
      weekly_avg: float | None
      ir_linked: bool | None
      handle: str | None   ("none found" or empty means no account)
      posts_incomplete: bool
    """
    cfg = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        cfg.update(thresholds)
    min_f = int(cfg["min_followers"])
    min_w = float(cfg["min_weekly_original_quote"])
    border_f = int(cfg["borderline_follower_floor"])
    border_w = min_w * float(cfg["borderline_weekly_ratio"])

    handle = (person.get("handle") or "").strip()
    if not handle or handle.lower() == "none found":
        return _result("no", False, None, "未找到个人 X 账号")

    followers = person.get("followers")
    weekly = person.get("weekly_avg")
    ir_linked = person.get("ir_linked")
    incomplete = bool(person.get("posts_incomplete"))

    if followers is None:
        return _result("unknown", False, None, "找到账号，但没有拿到粉丝数，不能判定达标")

    followers = int(followers)
    freq_ok = weekly is not None and weekly >= min_w
    # A lower bound already above the bar still qualifies when the timeline
    # was cut off before the window start.
    ir_ok = ir_linked is True
    followers_ok = followers > min_f

    if followers_ok and (freq_ok or ir_ok):
        why = []
        if freq_ok:
            why.append(f"近窗原创+引用周均 {weekly:.2f} ≥ {min_w:g}")
        if ir_ok:
            why.append("窗口内有财报/IR/产品发布相关帖，或有 IR 转引证据")
        if incomplete and freq_ok:
            why.append("时间线未翻完，周均是下限，已超过门槛")
        elif incomplete and not freq_ok:
            why.append("时间线未翻完，周均只是下限；本次靠 IR 联动达标")
        return _result("yes", False, None, "；".join(why))

    # A short timeline is not evidence that someone posts rarely.
    if incomplete and not ir_ok and not freq_ok:
        return _result(
            "unknown",
            False,
            None,
            "时间线没有翻完，周均只是下限，不能判成发帖不足",
        )

    # Borderline bands. These are also near misses.
    if followers_ok and weekly is not None and border_w <= weekly < min_w and not ir_ok:
        return _result(
            "borderline",
            True,
            "followers_ok_posting_borderline",
            f"粉丝 {followers} 超过 {min_f}，周均 {weekly:.2f} 接近但未到 {min_w:g}",
        )
    if border_f < followers <= min_f and freq_ok:
        return _result(
            "borderline",
            True,
            "posting_ok_followers_borderline",
            f"发帖达标，粉丝 {followers} 接近但未超过 {min_f}",
        )
    if followers_ok and weekly is None and not ir_ok:
        return _result(
            "unknown",
            False,
            None,
            "粉丝超过门槛，但发帖频率未知，且没有 IR 联动证据，不能判达标",
        )

    if followers_ok and weekly is not None and weekly < min_w and not ir_ok:
        return _result(
            "no",
            True,
            "followers_ok_low_posts",
            f"粉丝 {followers} 超过 {min_f}，但原创+引用周均 {weekly:.2f} < {min_w:g}，且未见 IR 联动",
        )
    if (not followers_ok) and freq_ok:
        return _result(
            "no",
            True,
            "posting_ok_low_followers",
            f"原创+引用周均 {weekly:.2f} ≥ {min_w:g}，但粉丝 {followers} ≤ {min_f}",
        )
    if not followers_ok and weekly is None:
        return _result("no", False, None, "粉丝未超过门槛；发帖频率未测到，不计入接近名单")
    return _result("no", False, None, "粉丝与发帖频率都未达到门槛")


def qualify_company(people: list[dict[str, Any]]) -> str:
    """Company status: yes > borderline > unknown > no."""
    states = [(p.get("qualify") or "no") for p in people]
    for level in ("yes", "borderline", "unknown"):
        if level in states:
            return level
    return "no"


def _result(qualify: str, near: bool, reason: str | None, detail: str) -> dict[str, Any]:
    return {
        "qualify": qualify,
        "near_miss": near,
        "near_miss_reason": reason,
        "qualify_detail": detail,
    }
