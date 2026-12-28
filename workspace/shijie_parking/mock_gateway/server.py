from __future__ import annotations

import base64
import csv
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

TZ_SHANGHAI = timezone(timedelta(hours=8))
DATA_DIR = Path(
    os.environ.get("SHIJIE_DATA_DIR") or (Path(__file__).resolve().parents[1] / "runtime")
)
API_KEY = os.environ.get("SHIJIE_GATEWAY_API_KEY", "xiqiao-local-key")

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


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(("offset:" + str(offset)).encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        if not raw.startswith("offset:"):
            raise ValueError("bad cursor prefix")
        offset = int(raw.split(":", 1)[1])
        if offset < 0:
            raise ValueError("negative cursor")
        return offset
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400, detail={"code": "invalid_cursor", "message": "游标无效"}
        ) from exc


class GatewayState:
    def __init__(self) -> None:
        self.transactions: dict[str, dict] = {}
        self.page_size = int(os.environ.get("GATEWAY_PAGE_SIZE", "7"))
        self.versions: dict[str, int] = {}
        self.requests: list[dict] = []
        self.repeat_cursor = 0
        self.load()

    def load(self) -> None:
        fixture = DATA_DIR / "gateway_transactions.json"
        if not fixture.exists():
            self.transactions = {}
            return
        payload = json.loads(fixture.read_text(encoding="utf-8"))
        self.transactions = {row["txnId"]: dict(row) for row in payload.get("transactions", [])}

    def record(self, path: str, query: dict[str, Any]) -> None:
        self.requests.append(
            {
                "path": path,
                "query": query,
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        )


state = GatewayState()
app = FastAPI(title="Xiqiao Payment contract simulator", version="1.0.0")


def _require_key(x_api_key: str | None) -> None:
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail={"code": "invalid_api_key"})


@app.get("/health")
def health():
    return {"status": "ok", "transactions": len(state.transactions)}


@app.get("/v2/transactions")
def list_transactions(
    lotCode: str = Query(...),
    businessDate: str = Query(...),
    cursor: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
):
    _require_key(x_api_key)
    state.record("/v2/transactions", {"lotCode": lotCode, "businessDate": businessDate, "cursor": cursor})
    try:
        datetime.fromisoformat(businessDate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "invalid_business_date"}) from exc
    rows = [
        row
        for row in state.transactions.values()
        if row.get("lotCode") == lotCode and business_date_of(row["occurredAt"]) == businessDate
    ]
    rows.sort(key=lambda row: (row["occurredAt"], row["txnId"]))
    offset = _decode_cursor(cursor) if cursor else 0
    page_size = max(1, state.page_size)
    page = rows[offset : offset + page_size]
    next_offset = offset + page_size
    next_cursor = _encode_cursor(next_offset) if next_offset < len(rows) else None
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
    return {"items": items, "nextCursor": next_cursor}


def build_statement_csv(business_date: str, version: int) -> bytes:
    rows = [
        row
        for row in state.transactions.values()
        if business_date_of(row["occurredAt"]) == business_date and row.get("status", "SETTLED") == "SETTLED"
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


@app.get("/v2/settlement-files/{business_date}")
def settlement_file(
    business_date: str,
    x_api_key: str | None = Header(default=None, alias="X-Api-Key"),
):
    _require_key(x_api_key)
    state.record("/v2/settlement-files/" + business_date, {})
    try:
        datetime.fromisoformat(business_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "invalid_business_date"}) from exc
    version = state.versions.get(business_date, 1)
    content = build_statement_csv(business_date, version)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"X-Statement-Version": str(version)},
    )


@app.get("/__control/requests")
def control_requests():
    return {"requests": state.requests}


@app.post("/__control/reset")
def control_reset():
    state.transactions = {}
    state.versions = {}
    state.requests = []
    state.repeat_cursor = 0
    state.page_size = int(os.environ.get("GATEWAY_PAGE_SIZE", "7"))
    state.load()
    return {"ok": True, "transactions": len(state.transactions)}


@app.post("/__control/cursor")
def control_cursor(payload: dict):
    state.repeat_cursor = int(payload.get("repeatCursor", 0))
    return {"repeatCursor": state.repeat_cursor}


@app.post("/__control/page-size")
def control_page_size(payload: dict):
    state.page_size = max(1, int(payload.get("pageSize", 7)))
    return {"pageSize": state.page_size}


@app.post("/__control/statement-version")
def control_statement_version(payload: dict):
    date = str(payload["businessDate"])
    state.versions[date] = int(payload["version"])
    return {"businessDate": date, "version": state.versions[date]}


@app.post("/__control/transactions")
def control_upsert(payload: dict):
    record = payload.get("transaction") or payload
    if "txnId" not in record:
        raise HTTPException(status_code=400, detail={"code": "missing_txn_id"})
    state.transactions[record["txnId"]] = record
    return {"ok": True, "txnId": record["txnId"]}


@app.post("/__control/transactions/delete")
def control_delete(payload: dict):
    txn_id = payload.get("txnId")
    existed = state.transactions.pop(txn_id, None) is not None
    return {"ok": True, "removed": existed}


@app.get("/__control/transactions")
def control_list():
    return {"items": sorted(state.transactions.values(), key=lambda row: (row["occurredAt"], row["txnId"]))}
