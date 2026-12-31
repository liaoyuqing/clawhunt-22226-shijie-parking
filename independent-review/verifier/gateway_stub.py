"""Independent XiQiao gateway double for the review verifier.

Implements the public gateway contract (transactions pagination and the
settlement CSV file endpoint) plus in-process controls used by tests.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

CST = timezone(timedelta(hours=8))

CSV_HEADER = [
    "recordType", "statementVersion", "businessDate", "lotCode", "txnId",
    "txnType", "occurredAt", "status", "memo", "amountFen", "feeFen",
]

TXN_FIELDS = (
    "txnId", "lotCode", "txnType", "amountFen", "feeFen",
    "occurredAt", "status", "memo",
)


def to_cst(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CST)
    return dt.astimezone(CST)


def business_date_of(text):
    return to_cst(text).date().isoformat()


def encode_cursor(offset):
    return base64.urlsafe_b64encode(("off:%d" % offset).encode("ascii")).decode("ascii")


def decode_cursor(cursor):
    raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("ascii")
    prefix, _, value = raw.partition(":")
    if prefix != "off" or not value.isdigit():
        raise ValueError("invalid cursor")
    return int(value)


def txn_signed_amount(txn):
    amount = int(txn["amountFen"])
    if txn.get("txnType") == "REFUND":
        return -abs(amount)
    return abs(amount)


def txn_signed_fee(txn):
    fee = int(txn.get("feeFen") or 0)
    if txn.get("txnType") == "REFUND":
        return -abs(fee)
    return abs(fee)


def format_signed(value):
    value = int(value)
    return ("+%d" % value) if value > 0 else str(value)


def statement_detail_from_txn(txn):
    return {
        "lotCode": txn["lotCode"],
        "txnId": txn["txnId"],
        "txnType": txn["txnType"],
        "occurredAt": txn["occurredAt"],
        "status": txn.get("status", "SETTLED"),
        "memo": txn.get("memo", ""),
        "amountFen": txn_signed_amount(txn),
        "feeFen": txn_signed_fee(txn),
    }


class GatewayState:
    """Mutable gateway state shared between the HTTP handler and tests."""

    def __init__(self, api_key, transactions):
        self.lock = threading.RLock()
        self.api_key = api_key
        self.transactions = [dict(t) for t in transactions]
        self.page_size = 7
        self.repeat_cursor = set()
        self.statements = {}
        self.requests = []

    def add_transaction(self, txn):
        with self.lock:
            self.transactions.append(dict(txn))

    def remove_transaction(self, txn_id):
        with self.lock:
            self.transactions = [t for t in self.transactions if t["txnId"] != txn_id]

    def set_page_size(self, size):
        with self.lock:
            self.page_size = int(size)

    def set_repeat_cursor(self, lot_code, business_date, enabled=True):
        with self.lock:
            key = (lot_code, business_date)
            if enabled:
                self.repeat_cursor.add(key)
            else:
                self.repeat_cursor.discard(key)

    def set_statement(self, business_date, version, rows=None):
        with self.lock:
            self.statements[business_date] = {
                "version": int(version),
                "rows": None if rows is None else [dict(r) for r in rows],
            }

    def default_statement_rows(self, business_date):
        rows = []
        for txn in self.transactions:
            if business_date_of(txn["occurredAt"]) != business_date:
                continue
            rows.append(statement_detail_from_txn(txn))
        rows.sort(key=lambda r: (r["lotCode"], r["occurredAt"], r["txnId"]))
        return rows

    def statement_rows(self, business_date):
        with self.lock:
            spec = self.statements.get(business_date)
            if spec is not None and spec["rows"] is not None:
                return [dict(r) for r in spec["rows"]]
            return self.default_statement_rows(business_date)

    def statement_payload(self, business_date):
        with self.lock:
            spec = self.statements.get(business_date)
            version = spec["version"] if spec is not None else 1
        rows = self.statement_rows(business_date)
        buf = io.StringIO()
        writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
        writer.writerow(CSV_HEADER)
        writer.writerow(["META", str(version), business_date] + [""] * 8)
        for r in rows:
            writer.writerow([
                "DETAIL", str(version), r.get("businessDate", business_date),
                r["lotCode"], r["txnId"], r["txnType"], r["occurredAt"],
                r.get("status", "SETTLED"), r.get("memo", ""),
                format_signed(r["amountFen"]), format_signed(r["feeFen"]),
            ])
        text = "\ufeff" + buf.getvalue()
        return version, text.encode("utf-8")

    def record(self, entry):
        with self.lock:
            self.requests.append(entry)

    def requests_for(self, path_prefix, **match):
        with self.lock:
            out = []
            for req in self.requests:
                if not req["path"].startswith(path_prefix):
                    continue
                if all(req.get(k) == v for k, v in match.items()):
                    out.append(req)
            return out

    def reset_requests(self):
        with self.lock:
            self.requests = []


def _make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep test output readable
            return

        def _send(self, status, body, content_type, extra_headers=None):
            if isinstance(body, bytes):
                payload = body
            else:
                payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            for key, value in (extra_headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(payload)

        def _json(self, status, obj):
            self._send(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

        def _check_key(self):
            provided = self.headers.get("X-Api-Key")
            if provided != state.api_key:
                self._json(401, {"detail": "invalid api key"})
                return False
            return True

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)

            if path == "/v2/transactions":
                self._handle_transactions(query)
                return
            if path.startswith("/v2/settlement-files/"):
                self._handle_statement(path)
                return
            self._json(404, {"detail": "not found"})

        def _handle_transactions(self, query):
            if not self._check_key():
                return
            lot_code = (query.get("lotCode") or [None])[0]
            business_date = (query.get("businessDate") or [None])[0]
            cursor = (query.get("cursor") or [None])[0]
            if not lot_code or not business_date:
                self._json(400, {"detail": "lotCode and businessDate are required"})
                return
            state.record({
                "path": "/v2/transactions", "method": "GET",
                "lotCode": lot_code, "businessDate": business_date,
                "cursor": cursor, "at": time.time(),
            })
            try:
                offset = decode_cursor(cursor) if cursor else 0
            except Exception:
                self._json(400, {"detail": "invalid cursor"})
                return
            with state.lock:
                matched = [
                    t for t in state.transactions
                    if t.get("lotCode") == lot_code
                    and business_date_of(t["occurredAt"]) == business_date
                ]
                matched.sort(key=lambda t: (to_cst(t["occurredAt"]), t["txnId"]))
                size = state.page_size
                repeat = (lot_code, business_date) in state.repeat_cursor
            page = matched[offset:offset + size]
            items = [{k: t.get(k) for k in TXN_FIELDS} for t in page]
            next_offset = offset + len(page)
            if next_offset >= len(matched):
                next_cursor = encode_cursor(offset) if repeat else None
            else:
                next_cursor = encode_cursor(next_offset)
            self._json(200, {"items": items, "nextCursor": next_cursor})

        def _handle_statement(self, path):
            if not self._check_key():
                return
            business_date = unquote(path.rsplit("/", 1)[1])
            version, payload = state.statement_payload(business_date)
            state.record({
                "path": "/v2/settlement-files/" + business_date, "method": "GET",
                "businessDate": business_date, "at": time.time(),
            })
            self._send(200, payload, "text/csv; charset=utf-8", {
                "X-Statement-Version": str(version),
            })

    return Handler


class _GatewayServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    daemon_threads = True
    allow_reuse_address = True


def start_gateway_server(state):
    server = _GatewayServer(("::", 0), _make_handler(state))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port
