from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class LoginIn(BaseModel):
    username: str
    password: str


class ManualLedgerIn(BaseModel):
    lotCode: str
    businessDate: str
    kind: str
    amountFen: int
    note: str = ""

    @field_validator("amountFen", mode="before")
    @classmethod
    def _integer_fen_only(cls, value):
        # Integer fen only: reject bools, fractional floats and numeric strings.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("amountFen must be an integer number of fen")
        return value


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