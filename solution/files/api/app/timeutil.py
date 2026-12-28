from __future__ import annotations

from datetime import datetime, timedelta, timezone

TZ_SHANGHAI = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone(TZ_SHANGHAI).isoformat(timespec="seconds")


def parse_occurred_at(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=TZ_SHANGHAI)
    return moment


def business_date_of(value: str) -> str:
    """Business day is the calendar date in UTC+08:00 (Asia/Shanghai)."""
    return parse_occurred_at(value).astimezone(TZ_SHANGHAI).date().isoformat()
