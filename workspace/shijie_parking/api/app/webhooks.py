from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Transaction
from .reconcile import recompute_reconciliation
from .timeutil import business_date_of, now_iso


class WebhookError(ValueError):
    def __init__(self, message: str, status_code: int = 400, code: str = "invalid_event"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def handle_webhook(db: Session, raw_body: bytes, headers: dict) -> tuple[int, dict]:
    """Initial webhook handler: no signature check, no event id persistence."""
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookError("body is not valid json") from exc
    event_id = payload.get("eventId")
    event_type = payload.get("eventType")
    data = payload.get("data") or {}
    if not event_id or not event_type or not data.get("txnId"):
        raise WebhookError("missing eventId, eventType or data.txnId")
    occurred_at = data.get("occurredAt")
    lot_code = data.get("lotCode")
    txn_type = data.get("txnType")
    status = data.get("status", "SETTLED")
    if not occurred_at or not lot_code or txn_type not in ("PAY", "REFUND"):
        raise WebhookError("invalid transaction payload")
    amount_fen = abs(int(data.get("amountFen", 0)))
    fee_fen = int(data.get("feeFen", 0))
    txn = db.get(Transaction, data["txnId"])
    if txn is None:
        txn = Transaction(
            txn_id=data["txnId"],
            lot_code=lot_code,
            business_date=business_date_of(occurred_at),
            txn_type=txn_type,
            amount_fen=amount_fen,
            fee_fen=fee_fen,
            occurred_at=occurred_at,
            status=status,
            memo=data.get("memo", ""),
            source="webhook",
            updated_at=now_iso(),
        )
        db.add(txn)
    else:
        # Initial workspace: arrival order always overwrites current state.
        txn.status = status
        txn.amount_fen = amount_fen
        txn.fee_fen = fee_fen
        txn.updated_at = now_iso()
    db.flush()
    lot = txn.lot_code
    business_date = business_date_of(txn.occurred_at)
    recompute_reconciliation(db, lot, business_date)
    return 200, {
        "eventId": event_id,
        "accepted": True,
        "applied": True,
        "txnId": txn.txn_id,
        "status": txn.status,
    }
