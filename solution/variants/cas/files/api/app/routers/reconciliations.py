from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import exists, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from ..cas_decisions import apply_decision_cas
from ..db import get_db
from ..deps import current_user, require_roles
from ..models import Reconciliation, ReconciliationDiff, User
from ..reconcile import DecisionError, detail_dict, summary_dict
from ..schemas import DecisionIn

router = APIRouter(prefix="/api/reconciliations", tags=["reconciliations"])


def _parse_day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_date", "message": "日期须为 YYYY-MM-DD"}
        ) from exc


@router.get("")
def list_reconciliations(
    lotCode: str | None = None,
    businessDate: str | None = None,
    diffType: str | None = None,
    dateFrom: str | None = None,
    dateTo: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Reconciliation).order_by(
        Reconciliation.business_date.desc(), Reconciliation.lot_code
    )
    if lotCode:
        stmt = stmt.where(Reconciliation.lot_code == lotCode)
    if businessDate:
        stmt = stmt.where(Reconciliation.business_date == _parse_day(businessDate))
    if dateFrom:
        stmt = stmt.where(Reconciliation.business_date >= _parse_day(dateFrom))
    if dateTo:
        stmt = stmt.where(Reconciliation.business_date <= _parse_day(dateTo))
    if diffType:
        stmt = stmt.where(
            exists(
                select(ReconciliationDiff.id).where(
                    ReconciliationDiff.lot_code == Reconciliation.lot_code,
                    ReconciliationDiff.business_date == Reconciliation.business_date,
                    ReconciliationDiff.diff_type == diffType,
                )
            )
        )
    rows = db.scalars(stmt).all()
    items = []
    for record in rows:
        summary = summary_dict(db, record)
        types = db.scalars(
            select(ReconciliationDiff.diff_type)
            .where(
                ReconciliationDiff.lot_code == record.lot_code,
                ReconciliationDiff.business_date == record.business_date,
            )
            .distinct()
        ).all()
        summary["diffTypes"] = sorted(set(types))
        items.append(summary)
    return {"items": items, "total": len(items)}


@router.get("/{lot_code}/{business_date}")
def get_reconciliation(
    lot_code: str,
    business_date: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    record = db.scalar(
        select(Reconciliation).where(
            Reconciliation.lot_code == lot_code,
            Reconciliation.business_date == _parse_day(business_date),
        )
    )
    if record is None:
        raise HTTPException(
            status_code=404, detail={"code": "not_found", "message": "该车场当日尚无日结对账"}
        )
    return detail_dict(db, record)


@router.post("/{lot_code}/{business_date}/decisions")
def decide(
    lot_code: str,
    business_date: str,
    payload: DecisionIn,
    user: User = Depends(require_roles("accountant", "admin")),
    db: Session = Depends(get_db),
):
    day = _parse_day(business_date)
    try:
        detail = apply_decision_cas(
            db,
            lot_code,
            day,
            payload.diffKey,
            payload.decision,
            payload.comment,
            payload.version,
            user.username,
        )
        db.commit()
    except DecisionError as exc:
        db.rollback()
        body = {"code": exc.code, "message": exc.message}
        if exc.current is not None:
            body["current"] = exc.current
        raise HTTPException(status_code=exc.status_code, detail=body) from exc
    except OperationalError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail={"code": "busy", "message": "数据库忙，请重试"}) from exc
    return detail
