from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_roles
from ..models import (
    ManualDecision,
    Reconciliation,
    ReconciliationDiff,
    User,
)
from ..schemas import DecisionIn
from ..timeutil import now_iso

router = APIRouter(prefix="/api/reconciliations", tags=["reconciliations"])

DIFF_TYPES = ("missing_locally", "local_only", "amount_mismatch", "fee_mismatch")


def _parse_day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "invalid_date", "message": "日期须为 YYYY-MM-DD"}
        ) from exc


def _summary(record: Reconciliation) -> dict:
    return {
        "lotCode": record.lot_code,
        "businessDate": record.business_date,
        "statementVersion": record.statement_version,
        "version": record.version,
        "localTxnCount": record.local_txn_count,
        "gatewayTxnCount": record.gateway_txn_count,
        "localNetFen": record.local_net_fen,
        "gatewayNetFen": record.gateway_net_fen,
        "localFeeFen": record.local_fee_fen,
        "gatewayFeeFen": record.gateway_fee_fen,
        "diffCount": record.diff_count,
        "openDiffCount": record.diff_count,
        "confirmedCount": 0,
        "writtenOffCount": 0,
        "computedAt": record.computed_at,
    }


def _diff_dict(diff: ReconciliationDiff) -> dict:
    return {
        "diffKey": diff.diff_key,
        "diffType": diff.diff_type,
        "txnId": diff.txn_id,
        "txnType": diff.txn_type,
        "localSignedFen": diff.local_signed_fen,
        "gatewaySignedFen": diff.gateway_signed_fen,
        "localFeeFen": diff.local_fee_fen,
        "gatewayFeeFen": diff.gateway_fee_fen,
        "detail": diff.detail,
    }


def _detail(db: Session, record: Reconciliation) -> dict:
    diffs = db.scalars(
        select(ReconciliationDiff)
        .where(
            ReconciliationDiff.lot_code == record.lot_code,
            ReconciliationDiff.business_date == record.business_date,
        )
        .order_by(ReconciliationDiff.txn_id)
    ).all()
    payload = _summary(record)
    payload["diffs"] = [_diff_dict(diff) for diff in diffs]
    payload["diffTypes"] = sorted({diff.diff_type for diff in diffs})
    return payload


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
        summary = _summary(record)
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
    return _detail(db, record)


@router.post("/{lot_code}/{business_date}/decisions")
def decide(
    lot_code: str,
    business_date: str,
    payload: DecisionIn,
    user: User = Depends(require_roles("accountant", "admin")),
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
    if payload.decision not in ("CONFIRMED", "WRITTEN_OFF"):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_decision", "message": "决定须为 CONFIRMED 或 WRITTEN_OFF"},
        )
    diff = db.scalar(
        select(ReconciliationDiff).where(
            ReconciliationDiff.lot_code == lot_code,
            ReconciliationDiff.business_date == record.business_date,
            ReconciliationDiff.diff_key == payload.diffKey,
        )
    )
    if diff is None:
        raise HTTPException(
            status_code=404, detail={"code": "diff_not_found", "message": "差异项不存在"}
        )
    # Initial workspace: no version check and no role enforcement.
    decision = db.scalar(
        select(ManualDecision).where(
            ManualDecision.lot_code == lot_code,
            ManualDecision.business_date == record.business_date,
            ManualDecision.diff_key == payload.diffKey,
        )
    )
    if decision is None:
        decision = ManualDecision(
            lot_code=lot_code,
            business_date=record.business_date,
            diff_key=payload.diffKey,
            decision=payload.decision,
            comment=payload.comment,
            decided_by=user.username,
            decided_at=now_iso(),
            decision_version=record.version,
        )
        db.add(decision)
    else:
        decision.decision = payload.decision
        decision.comment = payload.comment
        decision.decided_by = user.username
        decision.decided_at = now_iso()
        decision.decision_version = record.version
    db.commit()
    db.refresh(record)
    return _detail(db, record)
