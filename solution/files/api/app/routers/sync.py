from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_roles
from ..fen import signed_fee_fen, strict_int_fen
from ..gateway_client import (
    GatewayError,
    fetch_all_transactions,
    fetch_statement_bytes,
)
from ..lock import WRITE_LOCK
from ..models import Lot, Transaction, User
from ..reconcile import recompute_reconciliation
from ..schemas import SyncStatementsIn, SyncTransactionsIn
from ..statements import StatementError, import_statement
from ..timeutil import business_date_of, now_iso

router = APIRouter(prefix="/api/gateway", tags=["gateway-sync"])

STATUS_RANK = {"AUTH": 1, "SETTLED": 2}


def _parse_day(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_date", "message": field + " 须为 YYYY-MM-DD"}
        ) from exc


def _targets(payload: SyncTransactionsIn, db: Session) -> list[tuple[str, date]]:
    lot_codes = list(db.scalars(select(Lot.code).order_by(Lot.code)))
    if payload.lotCode and payload.businessDate:
        if payload.lotCode not in lot_codes:
            raise HTTPException(status_code=422, detail={"code": "invalid_lot", "message": "车场不存在"})
        return [(payload.lotCode, _parse_day(payload.businessDate, "businessDate"))]
    if payload.dateFrom and payload.dateTo:
        start = _parse_day(payload.dateFrom, "dateFrom")
        end = _parse_day(payload.dateTo, "dateTo")
        if end < start:
            raise HTTPException(status_code=422, detail={"code": "invalid_range", "message": "日期区间反了"})
        if (end - start).days > 62:
            raise HTTPException(status_code=422, detail={"code": "invalid_range", "message": "日期区间过长"})
        targets: list[tuple[str, date]] = []
        cursor = start
        while cursor <= end:
            for lot_code in lot_codes:
                targets.append((lot_code, cursor))
            cursor = cursor + timedelta(days=1)
        return targets
    raise HTTPException(
        status_code=422,
        detail={"code": "invalid_scope", "message": "须提供 lotCode+businessDate 或 dateFrom+dateTo"},
    )


@router.post("/sync/transactions")
def sync_transactions(
    payload: SyncTransactionsIn,
    user: User = Depends(require_roles("accountant", "admin")),
    db: Session = Depends(get_db),
):
    targets = _targets(payload, db)
    fetched: list[tuple[str, date, list[dict], int]] = []
    try:
        for lot_code, business_date in targets:
            items, page_count = fetch_all_transactions(lot_code, business_date.isoformat())
            for item in items:
                if item.get("txnType") not in ("PAY", "REFUND"):
                    raise GatewayError("gateway item has invalid txnType")
                try:
                    strict_int_fen(item.get("amountFen"), "amountFen")
                    signed_fee_fen(item.get("feeFen"), item.get("txnType"))
                except ValueError as exc:
                    raise GatewayError("gateway item must use integer fen: " + str(exc)) from exc
            fetched.append((lot_code, business_date, items, page_count))
    except GatewayError as exc:
        raise HTTPException(
            status_code=502, detail={"code": "gateway_error", "message": str(exc)}
        ) from exc
    pulled = pages = inserted = updated = skipped = 0
    with WRITE_LOCK:
        try:
            for lot_code, business_date, items, page_count in fetched:
                day_text = business_date.isoformat()
                pages += page_count
                for item in items:
                    pulled += 1
                    row = db.get(Transaction, item["txnId"])
                    occurred_at = item["occurredAt"]
                    incoming_status = item.get("status", "SETTLED")
                    if row is None:
                        db.add(
                            Transaction(
                                txn_id=item["txnId"],
                                lot_code=item.get("lotCode", lot_code),
                                business_date=business_date_of(occurred_at),
                                txn_type=item["txnType"],
                                amount_fen=abs(strict_int_fen(item["amountFen"])),
                                fee_fen=signed_fee_fen(item["feeFen"], item["txnType"]),
                                occurred_at=occurred_at,
                                status=incoming_status,
                                memo=item.get("memo", ""),
                                source="pull",
                                updated_at=now_iso(),
                            )
                        )
                        inserted += 1
                    else:
                        if STATUS_RANK.get(row.status, 0) > STATUS_RANK.get(incoming_status, 0):
                            skipped += 1
                        else:
                            row.lot_code = item.get("lotCode", lot_code)
                            row.business_date = business_date_of(occurred_at)
                            row.txn_type = item["txnType"]
                            row.amount_fen = abs(strict_int_fen(item["amountFen"]))
                            row.fee_fen = signed_fee_fen(item["feeFen"], item["txnType"])
                            row.occurred_at = occurred_at
                            row.status = incoming_status
                            row.memo = item.get("memo", "")
                            row.updated_at = now_iso()
                            updated += 1
                db.flush()
                recompute_reconciliation(db, lot_code, day_text, actor="sync:" + user.username)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return {
        "pulled": pulled,
        "pages": pages,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "lotDays": [
            {"lotCode": lot_code, "businessDate": business_date.isoformat()}
            for lot_code, business_date in targets
        ],
        "gatewayRequests": pages,
    }


@router.post("/sync/statements")
def sync_statements(
    payload: SyncStatementsIn,
    user: User = Depends(require_roles("accountant", "admin")),
    db: Session = Depends(get_db),
):
    _parse_day(payload.businessDate, "businessDate")
    try:
        content = fetch_statement_bytes(payload.businessDate)
    except GatewayError as exc:
        raise HTTPException(
            status_code=502, detail={"code": "gateway_error", "message": str(exc)}
        ) from exc
    with WRITE_LOCK:
        try:
            result = import_statement(db, payload.businessDate, content, actor=user.username)
            db.commit()
        except StatementError as exc:
            db.rollback()
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": str(exc), **exc.extra},
            ) from exc
        except Exception:
            db.rollback()
            raise
    return result