from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import AuditLog, Lot, StatementFile, StatementRow
from .reconcile import recompute_reconciliation
from .timeutil import now_iso

CSV_COLUMNS = [
    "recordType",
    "statementVersion",
    "businessDate",
    "lotCode",
    "txnId",
    "txnType",
    "occurredAt",
    "status",
    "memo",
    "amountFen",
    "feeFen",
]


class StatementError(ValueError):
    def __init__(
        self,
        message: str,
        status_code: int = 422,
        code: str = "invalid_statement",
        extra: dict | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.extra = extra or {}


def parse_statement(content: bytes, business_date: str, lot_codes: set[str]) -> tuple[int, list[dict], str]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StatementError("日结文件不是 UTF-8") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    raw_rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not raw_rows:
        raise StatementError("日结文件为空")
    header = [cell.strip() for cell in raw_rows[0]]
    if header != CSV_COLUMNS:
        raise StatementError("日结表头不符合契约")
    version: int | None = None
    rows: list[dict] = []
    seen_txn_ids: set[str] = set()
    seen_meta = False
    for raw in raw_rows[1:]:
        if len(raw) != len(CSV_COLUMNS):
            raise StatementError("日结行列数不为 11（含带逗号备注时可能被错误切分）")
        record = dict(zip(CSV_COLUMNS, raw))
        record_type = record["recordType"].strip()
        if record_type == "META":
            if seen_meta:
                raise StatementError("日结文件出现多条 META")
            try:
                meta_version = int(record["statementVersion"])
            except ValueError as exc:
                raise StatementError("META 版本不是整数") from exc
            if meta_version < 1:
                raise StatementError("版本须为正整数")
            if record["businessDate"].strip() != business_date:
                raise StatementError("META 营业日与请求不一致")
            version = meta_version
            seen_meta = True
            continue
        if record_type != "DETAIL":
            raise StatementError("未知 recordType：" + record_type)
        if not seen_meta or version is None:
            raise StatementError("DETAIL 出现在 META 之前")
        try:
            row_version = int(record["statementVersion"])
        except ValueError as exc:
            raise StatementError("DETAIL 版本不是整数") from exc
        if row_version != version:
            raise StatementError("DETAIL 版本与 META 不一致")
        if record["businessDate"].strip() != business_date:
            raise StatementError("DETAIL 营业日与请求不一致")
        lot_code = record["lotCode"].strip()
        if lot_code not in lot_codes:
            raise StatementError("未知车场：" + lot_code)
        txn_id = record["txnId"].strip()
        if not txn_id or txn_id in seen_txn_ids:
            raise StatementError("txnId 为空或重复")
        txn_type = record["txnType"].strip()
        if txn_type not in ("PAY", "REFUND"):
            raise StatementError("txnType 须为 PAY 或 REFUND")
        occurred_at = record["occurredAt"].strip()
        try:
            datetime.fromisoformat(occurred_at)
        except ValueError as exc:
            raise StatementError("occurredAt 无法解析") from exc
        if record["status"].strip() != "SETTLED":
            raise StatementError("日结明细状态须为 SETTLED")
        try:
            amount = int(record["amountFen"].strip())
            fee = int(record["feeFen"].strip())
        except ValueError as exc:
            raise StatementError("金额或手续费不是整数分") from exc
        if txn_type == "PAY" and amount < 0:
            raise StatementError("PAY 金额须为非负（带符号分）")
        if txn_type == "REFUND" and amount >= 0:
            raise StatementError("REFUND 金额须为负（带符号分）")
        seen_txn_ids.add(txn_id)
        rows.append(
            {
                "business_date": business_date,
                "lot_code": lot_code,
                "txn_id": txn_id,
                "txn_type": txn_type,
                "occurred_at": occurred_at,
                "status": "SETTLED",
                "memo": record["memo"],
                "signed_amount_fen": amount,
                "fee_fen": fee,
            }
        )
    if version is None:
        raise StatementError("缺少 META 行")
    return version, rows, hashlib.sha256(content).hexdigest()


def import_statement(db: Session, business_date: str, content: bytes, actor: str = "gateway") -> dict:
    lot_codes = set(db.scalars(select(Lot.code)))
    version, rows, content_hash = parse_statement(content, business_date, lot_codes)
    existing = db.get(StatementFile, business_date)
    if existing is not None:
        if version < existing.statement_version:
            raise StatementError(
                "日结版本较旧，拒绝用旧版覆盖新版",
                status_code=409,
                code="stale_statement_version",
                extra={"currentVersion": existing.statement_version},
            )
        if version == existing.statement_version:
            if existing.content_hash == content_hash:
                return {
                    "applied": False,
                    "reason": "unchanged",
                    "statementVersion": version,
                    "businessDate": business_date,
                    "rows": existing.row_count,
                    "recomputed": [],
                }
            raise StatementError(
                "同版本日结内容不同",
                status_code=409,
                code="statement_version_conflict",
                extra={"currentVersion": existing.statement_version},
            )
    db.execute(delete(StatementRow).where(StatementRow.business_date == business_date))
    for row in rows:
        db.add(StatementRow(**row))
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
    for lot_code in sorted(lot_codes):
        record = recompute_reconciliation(db, lot_code, business_date, actor="gateway:" + actor)
        if record is not None:
            recomputed.append(
                {"lotCode": lot_code, "version": record.version, "diffCount": record.diff_count}
            )
    db.add(
        AuditLog(
            at=now_iso(),
            actor=actor,
            action="statement.imported",
            lot_code=None,
            business_date=business_date,
            diff_key=None,
            detail=json.dumps(
                {"statementVersion": version, "rows": len(rows), "statementHash": content_hash[:12]},
                ensure_ascii=False,
            ),
        )
    )
    return {
        "applied": True,
        "statementVersion": version,
        "businessDate": business_date,
        "rows": len(rows),
        "recomputed": recomputed,
    }
