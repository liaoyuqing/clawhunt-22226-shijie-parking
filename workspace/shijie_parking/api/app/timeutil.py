from __future__ import annotations

from datetime import datetime, timezone


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def parse_occurred_at(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def business_date_of(value: str) -> str:
    """Return the business day of an occurredAt timestamp.

    Initial workspace: converts to UTC before taking the date.
    """
    return parse_occurred_at(value).astimezone(timezone.utc).date().isoformat()
