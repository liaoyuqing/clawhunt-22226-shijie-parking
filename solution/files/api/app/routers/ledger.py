from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_roles
from ..lock import WRITE_LOCK
from ..models import Lot, ManualLedger, Transaction, User
from ..schemas import ManualLedgerIn
from ..timeutil import now_iso

router = APIRouter(prefix="/api", tags=["ledger"])


def _check_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_date", "message": "日期须为 YYYY-MM-DD"}
        ) from exc


def _manual_dict(row: ManualLedger) -> dict:
    return {
        "id": row.id,
        "lotCode": row.lot_code,
        "businessDate": row.business_date,
        "kind": row.entry_kind,
        "amountFen": row.amount_fen,
        "note": row.note,
        "createdBy": row.created_by,
        "createdAt": row.created_at,
    }


def _txn_dict(row: Transaction) -> dict:
    signed = row.amount_fen if row.txn_type == "PAY" else -row.amount_fen
    return {
        "txnId": row.txn_id,
        "lotCode": row.lot_code,
        "businessDate": row.business_date,
        "txnType": row.txn_type,
        "amountFen": row.amount_fen,
        "signedAmountFen": signed,
        "feeFen": row.fee_fen,
        "occurredAt": row.occurred_at,
        "status": row.status,
        "memo": row.memo,
        "source": row.source,
    }


@router.get("/ledger/manual")
def list_manual(
    lotCode: str | None = None,
    businessDate: str | None = None,
    kind: str | None = None,
    dateFrom: str | None = None,
    dateTo: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(ManualLedger).order_by(ManualLedger.business_date, ManualLedger.id)
    if lotCode:
        stmt = stmt.where(ManualLedger.lot_code == lotCode)
    if businessDate:
        stmt = stmt.where(ManualLedger.business_date == _check_date(businessDate))
    if kind:
        stmt = stmt.where(ManualLedger.entry_kind == kind)
    if dateFrom:
        stmt = stmt.where(ManualLedger.business_date >= _check_date(dateFrom))
    if dateTo:
        stmt = stmt.where(ManualLedger.business_date <= _check_date(dateTo))
    rows = db.scalars(stmt).all()
    return {"items": [_manual_dict(row) for row in rows], "total": len(rows)}


@router.post("/ledger/manual", status_code=201)
def create_manual(
    payload: ManualLedgerIn,
    user: User = Depends(require_roles("cashier", "accountant", "admin")),
    db: Session = Depends(get_db),
):
    if db.get(Lot, payload.lotCode) is None:
        raise HTTPException(status_code=422, detail={"code": "invalid_lot", "message": "车场不存在"})
    business_date = _check_date(payload.businessDate)
    if payload.kind not in ("cash", "monthly_card"):
        raise HTTPException(
            status_code=422, detail={"code": "invalid_kind", "message": "类型须为 cash 或 monthly_card"}
        )
    if payload.amountFen <= 0:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_amount", "message": "金额须为正整数分"}
        )
    if len(payload.note) > 200:
        raise HTTPException(status_code=422, detail={"code": "invalid_note", "message": "备注过长"})
    row = ManualLedger(
        lot_code=payload.lotCode,
        business_date=business_date,
        entry_kind=payload.kind,
        amount_fen=payload.amountFen,
        note=payload.note,
        created_by=user.username,
        created_at=now_iso(),
    )
    with WRITE_LOCK:
        db.add(row)
        db.commit()
    db.refresh(row)
    return {"item": _manual_dict(row)}


@router.get("/transactions")
def list_transactions(
    lotCode: str | None = None,
    businessDate: str | None = None,
    txnType: str | None = None,
    dateFrom: str | None = None,
    dateTo: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conditions = []
    if lotCode:
        conditions.append(Transaction.lot_code == lotCode)
    if businessDate:
        conditions.append(Transaction.business_date == _check_date(businessDate))
    if txnType:
        conditions.append(Transaction.txn_type == txnType)
    if dateFrom:
        conditions.append(Transaction.business_date >= _check_date(dateFrom))
    if dateTo:
        conditions.append(Transaction.business_date <= _check_date(dateTo))
    total = db.scalar(select(func.count()).select_from(Transaction).where(*conditions)) or 0
    rows = db.scalars(
        select(Transaction)
        .where(*conditions)
        .order_by(Transaction.occurred_at, Transaction.txn_id)
        .limit(limit)
        .offset(offset)
    ).all()
    return {"items": [_txn_dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}
