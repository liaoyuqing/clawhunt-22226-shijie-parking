from __future__ import annotations

import json
import time

from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from .models import AuditLog, ManualDecision, Reconciliation, ReconciliationDiff
from .reconcile import DecisionError, detail_dict
from .timeutil import now_iso

DECISIONS = ("CONFIRMED", "WRITTEN_OFF")


def apply_decision_cas(
    db: Session,
    lot_code: str,
    business_date: str,
    diff_key: str,
    decision: str,
    comment: str,
    expected_version: int,
    actor: str,
) -> dict:
    """Correct alternative: conditional UPDATE (CAS) with retry, no process lock."""
    for attempt in range(25):
        try:
            return _attempt(
                db, lot_code, business_date, diff_key, decision, comment, expected_version, actor
            )
        except OperationalError:
            db.rollback()
            if attempt == 24:
                raise
            time.sleep(0.01 * (attempt + 1))
    raise RuntimeError("CAS retries exhausted")


def _attempt(
    db: Session,
    lot_code: str,
    business_date: str,
    diff_key: str,
    decision: str,
    comment: str,
    expected_version: int,
    actor: str,
) -> dict:
    if decision not in DECISIONS:
        raise DecisionError(422, "invalid_decision", "决定须为 CONFIRMED 或 WRITTEN_OFF")
    if not isinstance(expected_version, int):
        raise DecisionError(422, "version_required", "必须携带当前对账版本 version")
    record = db.scalar(
        select(Reconciliation).where(
            Reconciliation.lot_code == lot_code,
            Reconciliation.business_date == business_date,
        )
    )
    if record is None:
        raise DecisionError(404, "not_found", "该车场当日尚无日结对账")
    if record.version != expected_version:
        raise DecisionError(
            409, "version_conflict", "对账版本已变化，请基于最新状态重新确认", current=detail_dict(db, record)
        )
    diff = db.scalar(
        select(ReconciliationDiff).where(
            ReconciliationDiff.lot_code == lot_code,
            ReconciliationDiff.business_date == business_date,
            ReconciliationDiff.diff_key == diff_key,
        )
    )
    if diff is None:
        raise DecisionError(404, "diff_not_found", "差异项不存在")
    result = db.execute(
        update(Reconciliation)
        .where(Reconciliation.id == record.id, Reconciliation.version == expected_version)
        .values(version=expected_version + 1)
    )
    if result.rowcount != 1:
        db.rollback()
        latest = db.scalar(
            select(Reconciliation).where(
                Reconciliation.lot_code == lot_code,
                Reconciliation.business_date == business_date,
            )
        )
        raise DecisionError(
            409,
            "version_conflict",
            "对账版本已变化，请基于最新状态重新确认",
            current=detail_dict(db, latest) if latest is not None else None,
        )
    new_version = expected_version + 1
    row = db.scalar(
        select(ManualDecision).where(
            ManualDecision.lot_code == lot_code,
            ManualDecision.business_date == business_date,
            ManualDecision.diff_key == diff_key,
        )
    )
    previous = None
    if row is None:
        db.add(
            ManualDecision(
                lot_code=lot_code,
                business_date=business_date,
                diff_key=diff_key,
                decision=decision,
                comment=comment,
                decided_by=actor,
                decided_at=now_iso(),
                decision_version=new_version,
            )
        )
    else:
        previous = row.decision
        row.decision = decision
        row.comment = comment
        row.decided_by = actor
        row.decided_at = now_iso()
        row.decision_version = new_version
    db.add(
        AuditLog(
            at=now_iso(),
            actor=actor,
            action="decision.confirmed" if decision == "CONFIRMED" else "decision.written_off",
            lot_code=lot_code,
            business_date=business_date,
            diff_key=diff_key,
            detail=json.dumps(
                {
                    "decision": decision,
                    "previous": previous,
                    "comment": comment,
                    "versionBefore": expected_version,
                    "versionAfter": new_version,
                    "diffType": diff.diff_type,
                    "txnId": diff.txn_id,
                },
                ensure_ascii=False,
            ),
        )
    )
    db.flush()
    refreshed = db.scalar(select(Reconciliation).where(Reconciliation.id == record.id))
    return detail_dict(db, refreshed)
