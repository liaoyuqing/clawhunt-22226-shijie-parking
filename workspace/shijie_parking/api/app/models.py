from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Lot(Base):
    __tablename__ = "lots"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    city: Mapped[str] = mapped_column(String(40), nullable=False)
    spaces: Mapped[int] = mapped_column(Integer, nullable=False)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(40), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class AuthSession(Base):
    __tablename__ = "sessions"
    token: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ManualLedger(Base):
    __tablename__ = "manual_ledger"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lot_code: Mapped[str] = mapped_column(String(8), nullable=False)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    entry_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    amount_fen: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class Transaction(Base):
    __tablename__ = "transactions"
    txn_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    lot_code: Mapped[str] = mapped_column(String(8), nullable=False)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    txn_type: Mapped[str] = mapped_column(String(10), nullable=False)
    amount_fen: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_fen: Mapped[int] = mapped_column(Integer, nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    memo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source: Mapped[str] = mapped_column(String(12), nullable=False, default="pull")
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class StatementFile(Base):
    __tablename__ = "statement_files"
    business_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    statement_version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    received_at: Mapped[str] = mapped_column(String(40), nullable=False)


class StatementRow(Base):
    __tablename__ = "statement_rows"
    __table_args__ = (UniqueConstraint("business_date", "txn_id", name="uq_statement_row"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    lot_code: Mapped[str] = mapped_column(String(8), nullable=False)
    txn_id: Mapped[str] = mapped_column(String(64), nullable=False)
    txn_type: Mapped[str] = mapped_column(String(10), nullable=False)
    signed_amount_fen: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_fen: Mapped[int] = mapped_column(Integer, nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    memo: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Reconciliation(Base):
    __tablename__ = "reconciliations"
    __table_args__ = (UniqueConstraint("lot_code", "business_date", name="uq_reconciliation"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lot_code: Mapped[str] = mapped_column(String(8), nullable=False)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    statement_version: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    gateway_txn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    local_txn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gateway_net_fen: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    local_net_fen: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gateway_fee_fen: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    local_fee_fen: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    diff_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    computed_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ReconciliationDiff(Base):
    __tablename__ = "reconciliation_diffs"
    __table_args__ = (UniqueConstraint("lot_code", "business_date", "diff_key", name="uq_diff"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lot_code: Mapped[str] = mapped_column(String(8), nullable=False)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    diff_key: Mapped[str] = mapped_column(String(64), nullable=False)
    diff_type: Mapped[str] = mapped_column(String(24), nullable=False)
    txn_id: Mapped[str] = mapped_column(String(64), nullable=False)
    txn_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    local_signed_fen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gateway_signed_fen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    local_fee_fen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gateway_fee_fen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")


class ManualDecision(Base):
    __tablename__ = "manual_decisions"
    __table_args__ = (UniqueConstraint("lot_code", "business_date", "diff_key", name="uq_decision"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lot_code: Mapped[str] = mapped_column(String(8), nullable=False)
    business_date: Mapped[str] = mapped_column(String(10), nullable=False)
    diff_key: Mapped[str] = mapped_column(String(64), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    decided_by: Mapped[str] = mapped_column(String(40), nullable=False)
    decided_at: Mapped[str] = mapped_column(String(40), nullable=False)
    decision_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    body_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    received_at: Mapped[str] = mapped_column(String(40), nullable=False)
    receipt: Mapped[str] = mapped_column(Text, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[str] = mapped_column(String(40), nullable=False)
    actor: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    lot_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    business_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    diff_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
