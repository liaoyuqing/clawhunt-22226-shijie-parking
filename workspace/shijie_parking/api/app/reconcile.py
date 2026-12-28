from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import (
    Lot,
    ManualDecision,
    Reconciliation,
    ReconciliationDiff,
    StatementFile,
    StatementRow,
    Transaction,
)
from .timeutil import now_iso


def compute_diff_items(db: Session, lot_code: str, business_date: str) -> dict:
    """Initial reconciliation: matches transactions by id only."""
    local_rows = list(
        db.scalars(
            select(Transaction).where(
                Transaction.lot_code == lot_code,
                Transaction.business_date == business_date,
            )
        )
    )
    gateway_rows = list(
        db.scalars(
            select(StatementRow).where(
                StatementRow.lot_code == lot_code,
                StatementRow.business_date == business_date,
            )
        )
    )
    local_by_id = {row.txn_id: row for row in local_rows}
    gateway_by_id = {row.txn_id: row for row in gateway_rows}
    diffs: list[dict] = []
    for txn_id in sorted(set(local_by_id) - set(gateway_by_id)):
        row = local_by_id[txn_id]
        diffs.append(
            {
                "diff_key": txn_id,
                "diff_type": "local_only",
                "txn_id": txn_id,
                "txn_type": row.txn_type,
                "local_signed_fen": row.amount_fen,
                "gateway_signed_fen": None,
                "local_fee_fen": row.fee_fen,
                "gateway_fee_fen": None,
                "detail": "本地有、日结无",
            }
        )
    for txn_id in sorted(set(gateway_by_id) - set(local_by_id)):
        row = gateway_by_id[txn_id]
        diffs.append(
            {
                "diff_key": txn_id,
                "diff_type": "missing_locally",
                "txn_id": txn_id,
                "txn_type": row.txn_type,
                "local_signed_fen": None,
                "gateway_signed_fen": row.signed_amount_fen,
                "local_fee_fen": None,
                "gateway_fee_fen": row.fee_fen,
                "detail": "日结有、本地无",
            }
        )
    return {
        "local_txn_count": len(local_rows),
        "gateway_txn_count": len(gateway_rows),
        "local_net_fen": sum(row.amount_fen for row in local_rows),
        "gateway_net_fen": sum(row.signed_amount_fen for row in gateway_rows),
        "local_fee_fen": sum(row.fee_fen for row in local_rows),
        "gateway_fee_fen": sum(row.fee_fen for row in gateway_rows),
        "diffs": diffs,
    }


def recompute_reconciliation(db: Session, lot_code: str, business_date: str) -> Reconciliation | None:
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
    # Initial workspace: recompute clears earlier manual decisions for this day.
    db.execute(
        delete(ManualDecision).where(
            ManualDecision.lot_code == lot_code,
            ManualDecision.business_date == business_date,
        )
    )
    db.execute(
        delete(ReconciliationDiff).where(
            ReconciliationDiff.lot_code == lot_code,
            ReconciliationDiff.business_date == business_date,
        )
    )
    for item in computed["diffs"]:
        db.add(ReconciliationDiff(lot_code=lot_code, business_date=business_date, **item))
    return record
