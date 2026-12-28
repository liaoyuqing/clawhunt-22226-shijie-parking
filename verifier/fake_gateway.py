"""Independent Xiqiao gateway stand-in used by the verifier.

The SUT never sees this code; it only talks to it over the public /v2 HTTP
contract. Tests can mutate state directly to inject pagination, cursor repeats,
extra/fee-changed records and statement versions.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse, Response

TZ_SHANGHAI = timezone(timedelta(hours=8))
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


def business_date_of(occurred_at: str) -> str:
    return datetime.fromisoformat(occurred_at).astimezone(TZ_SHANGHAI).date().isoformat()


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(("offset:" + str(offset)).encode("utf-8")).decode("ascii")


def decode_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        if not raw.startswith("offset:"):
            raise ValueError("bad prefix")
        offset = int(raw.split(":", 1)[1])
        if offset < 0:
            raise ValueError("negative")
        return offset
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail={"code": "invalid_cursor"}) from exc


class GatewayState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.records: dict[str, dict] = {}
        self.page_size = 5
        self.versions: dict[str, int] = {}
        self.requests: list[dict] = []
        self.repeat_cursor = 0
        self.api_key = "xiqiao-local-key"
        self.fixture_path: str | None = None

    def reset(self, fixture_path: str, page_size: int = 5, api_key: str = "xiqiao-local-key") -> None:
        payload = json.loads(Path(fixture_path).read_text(encoding="utf-8"))
        with self.lock:
            self.records = {row["txnId"]: dict(row) for row in payload["transactions"]}
            self.page_size = page_size
            self.versions = {}
            self.requests = []
            self.repeat_cursor = 0
            self.api_key = api_key
            self.fixture_path = str(fixture_path)

    def baseline(self) -> list[dict]:
        assert self.fixture_path
        payload = json.loads(Path(self.fixture_path).read_text(encoding="utf-8"))
        return [dict(row) for row in payload["transactions"]]

    def add(self, record: dict) -> None:
        with self.lock:
            self.records[record["txnId"]] = dict(record)

    def remove(self, txn_id: str) -> None:
        with self.lock:
            self.records.pop(txn_id, None)

    def set_version(self, business_date: str, version: int) -> None:
        with self.lock:
            self.versions[business_date] = version

    def rows_for(self, lot_code: str, business_date: str) -> list[dict]:
        rows = [
            row
            for row in self.records.values()
            if row.get("lotCode") == lot_code and business_date_of(row["occurredAt"]) == business_date
        ]
        rows.sort(key=lambda row: (row["occurredAt"], row["txnId"]))
        return rows

    def statement_content(self, business_date: str) -> bytes:
        version = self.versions.get(business_date, 1)
        rows = [
            row
            for row in self.records.values()
            if business_date_of(row["occurredAt"]) == business_date
        ]
        rows.sort(key=lambda row: (row["lotCode"], row["txnId"]))
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(CSV_COLUMNS)
        writer.writerow(["META", str(version), business_date, "", "", "", "", "", "", "", ""])
        for row in rows:
            signed = row["amountFen"] if row["txnType"] == "PAY" else -row["amountFen"]
            writer.writerow(
                [
                    "DETAIL",
                    str(version),
                    business_date,
                    row["lotCode"],
                    row["txnId"],
                    row["txnType"],
                    row["occurredAt"],
                    row.get("status", "SETTLED"),
                    row.get("memo", ""),
                    ("+" if signed >= 0 else "") + str(signed),
                    str(row["feeFen"]),
                ]
            )
        return buffer.getvalue().encode("utf-8-sig")


state = GatewayState()
app = FastAPI(title="Verifier fake Xiqiao gateway")


@app.get("/health")
def health():
    return {"status": "ok", "records": len(state.records)}


@app.get("/v2/transactions")
def v2_transactions(
    lotCode: str = Query(...),
    businessDate: str = Query(...),
    cursor: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
):
    with state.lock:
        state.requests.append(
            {
                "path": "/v2/transactions",
                "lotCode": lotCode,
                "businessDate": businessDate,
                "cursor": cursor,
                "apiKey": x_api_key,
            }
        )
        if x_api_key != state.api_key:
            raise HTTPException(status_code=401, detail={"code": "invalid_api_key"})
        rows = state.rows_for(lotCode, businessDate)
        offset = decode_cursor(cursor) if cursor else 0
        page = rows[offset : offset + state.page_size]
        next_offset = offset + state.page_size
        next_cursor = encode_cursor(next_offset) if next_offset < len(rows) else None
        if cursor is not None and state.repeat_cursor > 0:
            state.repeat_cursor -= 1
            next_cursor = cursor
        items = [
            {
                "txnId": row["txnId"],
                "lotCode": row["lotCode"],
                "txnType": row["txnType"],
                "amountFen": row["amountFen"],
                "feeFen": row["feeFen"],
                "occurredAt": row["occurredAt"],
                "status": row.get("status", "SETTLED"),
                "memo": row.get("memo", ""),
            }
            for row in page
        ]
    return JSONResponse({"items": items, "nextCursor": next_cursor})


@app.get("/v2/settlement-files/{business_date}")
def v2_statement(
    business_date: str,
    x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
):
    with state.lock:
        state.requests.append(
            {"path": "/v2/settlement-files/" + business_date, "apiKey": x_api_key}
        )
        if x_api_key != state.api_key:
            raise HTTPException(status_code=401, detail={"code": "invalid_api_key"})
        content = state.statement_content(business_date)
        version = state.versions.get(business_date, 1)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"X-Statement-Version": str(version)},
    )
