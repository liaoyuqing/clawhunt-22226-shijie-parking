from __future__ import annotations

import hashlib
import hmac
import json
import time

from sqlalchemy.orm import Session

from . import config
from .fen import signed_fee_fen, strict_int_fen
from .models import AuditLog, Transaction, WebhookEvent
from .reconcile import recompute_reconciliation
from .timeutil import business_date_of, now_iso

STATUS_RANK = {"AUTH": 1, "SETTLED": 2}
EVENT_TYPES = ("transaction.authorized", "transaction.settled", "transaction.refunded")


class WebhookError(ValueError):
    def __init__(self, message: str, status_code: int = 400, code: str = "invalid_event"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def verify_signature(headers: dict, raw_body: bytes) -> int:
    timestamp = headers.get("x-timestamp")
    signature = headers.get("x-signature")
    if not timestamp or not signature:
        raise WebhookError("缺少签名请求头", 401, "missing_signature")
    try:
        stamp = int(timestamp)
    except (TypeError, ValueError) as exc:
        raise WebhookError("时间戳无效", 401, "invalid_timestamp") from exc
    if abs(int(time.time()) - stamp) > config.WEBHOOK_TOLERANCE_SECONDS:
        raise WebhookError("时间戳超出 300 秒窗口", 401, "timestamp_expired")
    expected = hmac.new(
        config.webhook_secret().encode("utf-8"),
        timestamp.encode("utf-8") + b"." + raw_body,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature.strip().lower()):
        raise WebhookError("签名不匹配", 401, "invalid_signature")
    return stamp


def handle_webhook(db: Session, raw_body: bytes, headers: dict) -> tuple[int, dict]:
    verify_signature(headers, raw_body)
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookError("请求体不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise WebhookError("请求体须为 JSON 对象")
    event_id = payload.get("eventId")
    event_type = payload.get("eventType")
    data = payload.get("data") or {}
    if not event_id or event_type not in EVENT_TYPES or not isinstance(data, dict):
        raise WebhookError("缺少 eventId、eventType 或 data")
    if not data.get("txnId") or not data.get("lotCode") or not data.get("occurredAt"):
        raise WebhookError("事件缺少 txnId、lotCode 或 occurredAt")
    txn_type = data.get("txnType")
    status = data.get("status")
    if txn_type not in ("PAY", "REFUND"):
        raise WebhookError("txnType 须为 PAY 或 REFUND")
    expected_status = "AUTH" if event_type == "transaction.authorized" else "SETTLED"
    if status != expected_status:
        raise WebhookError("事件类型与状态不匹配")
    try:
        datetime_from_iso(str(data["occurredAt"]))
    except (ValueError, TypeError) as exc:
        raise WebhookError("时间字段无效") from exc
    if "amountFen" not in data or "feeFen" not in data:
        raise WebhookError("事件缺少 amountFen 或 feeFen")
    try:
        raw_amount = strict_int_fen(data["amountFen"], "amountFen")
        fee_fen = signed_fee_fen(data["feeFen"], txn_type)
    except ValueError as exc:
        raise WebhookError("金额与手续费须为整数分，不接受浮点或字符串") from exc
    if txn_type == "PAY" and raw_amount < 0:
        raise WebhookError("PAY 金额须为非负整数分")
    amount_fen = abs(raw_amount)

    body_hash = hashlib.sha256(raw_body).hexdigest()
    existing_event = db.get(WebhookEvent, event_id)
    if existing_event is not None:
        if existing_event.body_hash != body_hash:
            raise WebhookError("同 eventId 不同请求体", 409, "event_conflict")
        return 200, json.loads(existing_event.receipt)

    txn_id = str(data["txnId"])
    lot_code = str(data["lotCode"])
    business_date = business_date_of(str(data["occurredAt"]))
    row = db.get(Transaction, txn_id)
    applied = True
    new_rank = STATUS_RANK[status]
    if row is None:
        row = Transaction(
            txn_id=txn_id,
            lot_code=lot_code,
            business_date=business_date,
            txn_type=txn_type,
            amount_fen=amount_fen,
            fee_fen=fee_fen,
            occurred_at=str(data["occurredAt"]),
            status=status,
            memo=str(data.get("memo", "")),
            source="webhook",
            updated_at=now_iso(),
        )
        db.add(row)
        db.flush()
    elif STATUS_RANK.get(row.status, 0) > new_rank:
        applied = False
    else:
        row.lot_code = lot_code
        row.business_date = business_date
        row.txn_type = txn_type
        row.amount_fen = amount_fen
        row.fee_fen = fee_fen
        row.occurred_at = str(data["occurredAt"])
        row.status = status
        if data.get("memo") is not None:
            row.memo = str(data.get("memo", ""))
        row.source = "webhook"
        row.updated_at = now_iso()
        db.flush()

    recomputed: list[dict] = []
    if applied:
        record = recompute_reconciliation(
            db, row.lot_code, business_date, actor="webhook:" + str(event_id)
        )
        if record is not None:
            recomputed.append(
                {
                    "lotCode": record.lot_code,
                    "businessDate": record.business_date,
                    "version": record.version,
                }
            )
    receipt = {
        "eventId": str(event_id),
        "accepted": True,
        "applied": applied,
        "txnId": row.txn_id,
        "status": row.status,
        "recomputed": recomputed,
    }
    if not applied:
        receipt["reason"] = "stale_status"
    db.add(
        WebhookEvent(
            event_id=str(event_id),
            body_hash=body_hash,
            event_type=str(event_type),
            received_at=now_iso(),
            receipt=json.dumps(receipt, ensure_ascii=False, sort_keys=True),
        )
    )
    db.add(
        AuditLog(
            at=now_iso(),
            actor="gateway",
            action="webhook.applied" if applied else "webhook.ignored_stale",
            lot_code=row.lot_code,
            business_date=business_date,
            diff_key=None,
            detail=json.dumps(
                {
                    "eventId": str(event_id),
                    "eventType": str(event_type),
                    "txnId": row.txn_id,
                    "txnType": row.txn_type,
                    "status": row.status,
                    "amountFen": row.amount_fen,
                    "feeFen": row.fee_fen,
                },
                ensure_ascii=False,
            ),
        )
    )
    return 200, receipt


def datetime_from_iso(value: str) -> object:
    from datetime import datetime

    return datetime.fromisoformat(value)