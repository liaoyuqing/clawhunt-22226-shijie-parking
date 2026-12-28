from __future__ import annotations

import json
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import (
    AuditLog,
    Lot,
    ManualDecision,
    Reconciliation,
    ReconciliationDiff,
    StatementFile,
    StatementRow,
    Transaction,
)
from .timeutil import now_iso

DECISIONS = ("CONFIRMED", "WRITTEN_OFF")


class DecisionError(ValueError):
    def __init__(self, status_code: int, code: str, message: str, current: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.current = current


def signed_local(row: Transaction) -> int:
    return row.amount_fen if row.txn_type == "PAY" else -row.amount_fen


def compute_diff_items(db: Session, lot_code: str, business_date: str) -> dict:
    local_rows = list(
        db.scalars(
            select(Transaction).where(
                Transaction.lot_code == lot_code,
                Transaction.business_date == business_date,
                Transaction.status == "SETTLED",
            )
        )
    )
    gateway_rows = list(
        db.scalars(
            select(StatementRow).where(
                StatementRow.lot_code == lot_code,
                StatementRow.business_date == business_date,
                StatementRow.status == "SETTLED",
            )
        )
    )
    local_by_id = {row.txn_id: row for row in local_rows}
    gateway_by_id = {row.txn_id: row for row in gateway_rows}
    diffs: list[dict] = []
    for txn_id in sorted(set(local_by_id) | set(gateway_by_id)):
        local = local_by_id.get(txn_id)
        gateway = gateway_by_id.get(txn_id)
        base = {
            "diff_key": txn_id,
            "txn_id": txn_id,
            "txn_type": (local.txn_type if local is not None else gateway.txn_type),
            "local_signed_fen": signed_local(local) if local is not None else None,
            "gateway_signed_fen": gateway.signed_amount_fen if gateway is not None else None,
            "local_fee_fen": local.fee_fen if local is not None else None,
            "gateway_fee_fen": gateway.fee_fen if gateway is not None else None,
        }
        if local is None:
            diffs.append({**base, "diff_type": "missing_locally", "detail": "日结有、本地无"})
        elif gateway is None:
            diffs.append({**base, "diff_type": "local_only", "detail": "本地有、日结无"})
        elif local.txn_type != gateway.txn_type or signed_local(local) != gateway.signed_amount_fen:
            diffs.append(
                {
                    **base,
                    "diff_type": "amount_mismatch",
                    "detail": "类型或带符号分金额不一致：本地 "
                    + local.txn_type
                    + " "
                    + str(signed_local(local))
                    + "，日结 "
                    + gateway.txn_type
                    + " "
                    + str(gateway.signed_amount_fen),
                }
            )
        elif local.fee_fen != gateway.fee_fen:
            diffs.append(
                {
                    **base,
                    "diff_type": "fee_mismatch",
                    "detail": "手续费不一致：本地 " + str(local.fee_fen) + "，日结 " + str(gateway.fee_fen),
                }
            )
    return {
        "local_txn_count": len(local_rows),
        "gateway_txn_count": len(gateway_rows),
        "local_net_fen": sum(signed_local(row) for row in local_rows),
        "gateway_net_fen": sum(row.signed_amount_fen for row in gateway_rows),
        "local_fee_fen": sum(row.fee_fen for row in local_rows),
        "gateway_fee_fen": sum(row.fee_fen for row in gateway_rows),
        "diffs": diffs,
    }


def recompute_reconciliation(
    db: Session,
    lot_code: str,
    business_date: str,
    actor: str = "system",
) -> Reconciliation | None:
    """Rebuild one lot-day from local ledger + imported statement; keep decisions."""
    statement = db.get(StatementFile, business_date)
    if statement is None:
        return None
    computed = compute_diff_items(db, lot_code, business_date)
    record = db.scalar(
        select(Reconciliation).where(
            Reconciliation.lot_code == lot_code,
            Reconciliation.business_date == business_date,
        )
    )
    if record is None:
        record = Reconciliation(
            lot_code=lot_code,
            business_date=business_date,
            statement_version=statement.statement_version,
            version=1,
            computed_at=now_iso(),
        )
        db.add(record)
    else:
        record.version = record.version + 1
    record.statement_version = statement.statement_version
    record.local_txn_count = computed["local_txn_count"]
    record.gateway_txn_count = computed["gateway_txn_count"]
    record.local_net_fen = computed["local_net_fen"]
    record.gateway_net_fen = computed["gateway_net_fen"]
    record.local_fee_fen = computed["local_fee_fen"]
    record.gateway_fee_fen = computed["gateway_fee_fen"]
    record.diff_count = len(computed["diffs"])
    record.computed_at = now_iso()
    db.execute(
        delete(ReconciliationDiff).where(
            ReconciliationDiff.lot_code == lot_code,
            ReconciliationDiff.business_date == business_date,
        )
    )
    for item in computed["diffs"]:
        db.add(ReconciliationDiff(lot_code=lot_code, business_date=business_date, **item))
    db.add(
        AuditLog(
            at=now_iso(),
            actor=actor,
            action="reconcile.recomputed",
            lot_code=lot_code,
            business_date=business_date,
            diff_key=None,
            detail=json.dumps(
                {
                    "version": record.version,
                    "statementVersion": statement.statement_version,
                    "diffCount": len(computed["diffs"]),
                    "diffTypes": sorted({item["diff_type"] for item in computed["diffs"]}),
                },
                ensure_ascii=False,
            ),
        )
    )
    return record


def decision_dict(decision: ManualDecision) -> dict:
    return {
        "diffKey": decision.diff_key,
        "decision": decision.decision,
        "comment": decision.comment,
        "decidedBy": decision.decided_by,
        "decidedAt": decision.decided_at,
        "decisionVersion": decision.decision_version,
    }


def summary_dict(db: Session, record: Reconciliation) -> dict:
    decisions = list(
        db.scalars(
            select(ManualDecision).where(
                ManualDecision.lot_code == record.lot_code,
                ManualDecision.business_date == record.business_date,
            )
        )
    )
    diff_ids = set(
        db.scalars(
            select(ReconciliationDiff.diff_key).where(
                ReconciliationDiff.lot_code == record.lot_code,
                ReconciliationDiff.business_date == record.business_date,
            )
        )
    )
    live = [d for d in decisions if d.diff_key in diff_ids]
    confirmed = sum(1 for d in live if d.decision == "CONFIRMED")
    written_off = sum(1 for d in live if d.decision == "WRITTEN_OFF")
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
        "openDiffCount": record.diff_count - confirmed - written_off,
        "confirmedCount": confirmed,
        "writtenOffCount": written_off,
        "computedAt": record.computed_at,
    }


def detail_dict(db: Session, record: Reconciliation) -> dict:
    diffs = list(
        db.scalars(
            select(ReconciliationDiff)
            .where(
                ReconciliationDiff.lot_code == record.lot_code,
                ReconciliationDiff.business_date == record.business_date,
            )
            .order_by(ReconciliationDiff.txn_id)
        )
    )
    decisions = list(
        db.scalars(
            select(ManualDecision)
            .where(
                ManualDecision.lot_code == record.lot_code,
                ManualDecision.business_date == record.business_date,
            )
            .order_by(ManualDecision.diff_key)
        )
    )
    by_key = {decision.diff_key: decision for decision in decisions}
    payload = summary_dict(db, record)
    payload["diffTypes"] = sorted({diff.diff_type for diff in diffs})
    payload["diffs"] = [
        {
            "diffKey": diff.diff_key,
            "diffType": diff.diff_type,
            "txnId": diff.txn_id,
            "txnType": diff.txn_type,
            "localSignedFen": diff.local_signed_fen,
            "gatewaySignedFen": diff.gateway_signed_fen,
            "localFeeFen": diff.local_fee_fen,
            "gatewayFeeFen": diff.gateway_fee_fen,
            "detail": diff.detail,
            "decision": decision_dict(by_key[diff.diff_key]) if diff.diff_key in by_key else None,
        }
        for diff in diffs
    ]
    payload["decisions"] = [decision_dict(decision) for decision in decisions]
    return payload


def apply_decision(
    db: Session,
    lot_code: str,
    business_date: str,
    diff_key: str,
    decision: str,
    comment: str,
    expected_version: int,
    actor: str,
) -> dict:
    """Confirm or write off one difference with optimistic version checking.

    Caller must hold WRITE_LOCK and own the transaction. Raises DecisionError(404/422/409).
    """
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
            409,
            "version_conflict",
            "对账版本已变化，请基于最新状态重新确认",
            current=detail_dict(db, record),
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
    before_version = record.version
    record.version = record.version + 1
    row = db.scalar(
        select(ManualDecision).where(
            ManualDecision.lot_code == lot_code,
            ManualDecision.business_date == business_date,
            ManualDecision.diff_key == diff_key,
        )
    )
    previous = None
    if row is None:
        row = ManualDecision(
            lot_code=lot_code,
            business_date=business_date,
            diff_key=diff_key,
            decision=decision,
            comment=comment,
            decided_by=actor,
            decided_at=now_iso(),
            decision_version=record.version,
        )
        db.add(row)
    else:
        previous = row.decision
        row.decision = decision
        row.comment = comment
        row.decided_by = actor
        row.decided_at = now_iso()
        row.decision_version = record.version
    db.flush()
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
                    "versionBefore": before_version,
                    "versionAfter": record.version,
                    "diffType": diff.diff_type,
                    "txnId": diff.txn_id,
                },
                ensure_ascii=False,
            ),
        )
    )
    return detail_dict(db, record)
