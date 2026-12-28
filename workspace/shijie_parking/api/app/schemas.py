from __future__ import annotations

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str
    password: str


class ManualLedgerIn(BaseModel):
    lotCode: str
    businessDate: str
    kind: str
    amountFen: int
    note: str = ""


class SyncTransactionsIn(BaseModel):
    lotCode: str | None = None
    businessDate: str | None = None
    dateFrom: str | None = None
    dateTo: str | None = None


class SyncStatementsIn(BaseModel):
    businessDate: str


class DecisionIn(BaseModel):
    diffKey: str
    decision: str
    comment: str = Field(default="", max_length=500)
    version: int | None = None
