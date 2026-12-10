"""新加坡时间（SGT，UTC+8，无夏令时）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

SGT = timezone(timedelta(hours=8))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_sgt() -> datetime:
    return now_utc().astimezone(SGT)


def to_sgt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(SGT)


def fmt_sgt(dt: datetime | None = None) -> str:
    dt = to_sgt(dt or now_sgt())
    return dt.strftime("%Y-%m-%d %H:%M:%S SGT (UTC+8)")


def iso_sgt(dt: datetime | None = None) -> str:
    dt = to_sgt(dt or now_sgt())
    return dt.isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def sgt_date(dt: datetime | None = None) -> str:
    return to_sgt(dt or now_sgt()).strftime("%Y-%m-%d")
