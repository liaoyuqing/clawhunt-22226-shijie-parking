from __future__ import annotations

import hashlib

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import Lot, StatementFile, StatementRow
from .reconcile import recompute_reconciliation
from .timeutil import now_iso


class StatementError(ValueError):
    def __init__(self, message: str, status_code: int = 422, code: str = "invalid_statement"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def import_statement(db: Session, business_date: str, content: bytes) -> dict:
    """Initial statement import: naive comma split, no version guard."""
    text = content.decode("utf-8-sig", errors="replace")
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise StatementError("statement has no rows")
    rows: list[dict] = []
    version: int | None = None
    for line in lines[1:]:
        cols = line.split(",")
        if cols[0] == "META":
            version = int(cols[1])
            continue
        if cols[0] != "DETAIL":
            continue
        try:
            rows.append(
                {
                    "business_date": business_date,
                    "lot_code": cols[3],
                    "txn_id": cols[4],
                    "txn_type": cols[5],
                    "occurred_at": cols[6],
                    "status": cols[7],
                    "memo": cols[8],
                    "signed_amount_fen": int(cols[9]),
                    "fee_fen": int(cols[10]),
                }
            )
        except (IndexError, ValueError) as exc:
            raise StatementError("cannot parse statement row") from exc
    if version is None:
        raise StatementError("missing META row")
    content_hash = hashlib.sha256(content).hexdigest()
    db.execute(delete(StatementRow).where(StatementRow.business_date == business_date))
    for row in rows:
        db.add(StatementRow(**row))
    existing = db.get(StatementFile, business_date)
    if existing is None:
        db.add(
            StatementFile(
                business_date=business_date,
                statement_version=version,
                content_hash=content_hash,
                row_count=len(rows),
                received_at=now_iso(),
            )
        )
    else:
        existing.statement_version = version
        existing.content_hash = content_hash
        existing.row_count = len(rows)
        existing.received_at = now_iso()
    db.flush()
    recomputed = []
    for lot_code in db.scalars(select(Lot.code).order_by(Lot.code)):
        record = recompute_reconciliation(db, lot_code, business_date)
        if record is not None:
            recomputed.append(
                {"lotCode": lot_code, "version": record.version, "diffCount": record.diff_count}
            )
    return {
        "applied": True,
        "statementVersion": version,
        "businessDate": business_date,
        "rows": len(rows),
        "recomputed": recomputed,
    }
