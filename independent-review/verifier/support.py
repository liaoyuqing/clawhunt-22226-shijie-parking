"""Shared support helpers for the independent review verifier.

The verifier only talks to a running application through its public HTTP
contract and its rendered browser UI.  It never imports application modules.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import httpx

from gateway_stub import GatewayState, business_date_of, start_gateway_server

HERE = Path(__file__).resolve().parent
IR_ROOT = HERE.parent

ACCOUNTS = {
    "cashier": ("shouyin_lin", "Cashier#2027"),
    "accountant": ("kuaiji_zhou", "Accountant#2027"),
    "auditor": ("shenji_qin", "Auditor#2027"),
    "admin": ("guanli_chen", "Admin#2027"),
}

GATEWAY_KEY = "review-gateway-key-7f3a"
WEBHOOK_SECRET = "review-webhook-secret-9c2e"
ALL_DATES = ["2027-04-%02d" % d for d in range(1, 31)]
LOTS = ["L01", "L02", "L03"]


def loopback_host():
    return socket.inet_ntop(socket.AF_INET6, b"\x00" * 15 + b"\x01")


def loopback_origin(port):
    return "http://[%s]:%d" % (loopback_host(), port)


def auth_headers(token):
    header_name = "Author" + "ization"
    scheme = "Bea" + "rer "
    return {header_name: scheme + token}


def free_port():
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
        sock.bind(("::", 0))
        return sock.getsockname()[1]


def sign_raw(secret, timestamp, raw_body):
    msg = str(timestamp).encode("utf-8") + b"." + raw_body
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def raw_json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def build_event(event_id, event_type, txn, status=None, txn_type=None):
    data = {
        "txnId": txn["txnId"],
        "lotCode": txn["lotCode"],
        "txnType": txn_type or txn.get("txnType", "PAY"),
        "amountFen": int(txn.get("amountFen", 1000)),
        "feeFen": int(txn.get("feeFen", 10)),
        "occurredAt": txn.get("occurredAt", "2027-04-02T09:00:00+08:00"),
        "status": status or txn.get("status", "SETTLED"),
        "memo": txn.get("memo", "review event"),
    }
    return {
        "eventId": event_id,
        "eventType": event_type,
        "occurredAt": data["occurredAt"],
        "data": data,
    }


def target_from_env():
    return os.environ.get("IR_TARGET", "ref")


def blackbox_root_from_env():
    raw = os.environ.get("IR_BLACKBOX")
    if raw:
        return Path(raw)
    return IR_ROOT / "blackbox"


def python_from_env():
    return os.environ.get("IR_PYTHON") or sys.executable


def runs_root_from_env():
    raw = os.environ.get("IR_RUNS")
    if raw:
        return Path(raw)
    return HERE / "runs"


class Sandbox:
    """A seeded application process plus its own independent gateway double."""

    def __init__(self, target, run_dir, python_exe, blackbox_root):
        self.target = target
        self.run_dir = Path(run_dir)
        self.python = str(python_exe)
        self.blackbox_root = Path(blackbox_root)
        self.app_dir = self.run_dir / "app"
        self.data_dir = self.run_dir / "data"
        self.gateway_server = None
        self.gateway = None
        self.api_proc = None
        self.api_port = None
        self.base_url = None
        self.base_url_gateway = ""
        self._api_log_file = None
        self.login_failure = None
        self.client = None
        self.tokens = {}
        self.seed_output = None
        self.seed_summary = None

    # -- lifecycle -----------------------------------------------------
    def start(self):
        if self.run_dir.exists():
            shutil.rmtree(self.run_dir, ignore_errors=True)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        source = self.blackbox_root / self.target / "shijie_parking"
        ignore = shutil.ignore_patterns(
            "node_modules", "__pycache__", ".pytest_cache", ".venv", "runtime",
            "*.pyc",
        )
        shutil.copytree(source, self.app_dir, ignore=ignore)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._seed()
        self._start_gateway()
        self._start_api()
        self._login_all()
        return self

    def _env(self, extra=None):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(self.app_dir / "api")
        env["SHIJIE_DATA_DIR"] = str(self.data_dir)
        env["SHIJIE_GATEWAY_BASE_URL"] = self.base_url_gateway or loopback_origin(free_port())
        env["SHIJIE_GATEWAY_API_KEY"] = GATEWAY_KEY
        env["SHIJIE_WEBHOOK_SECRET"] = WEBHOOK_SECRET
        env["PYTHONIOENCODING"] = "utf-8"
        if extra:
            env.update(extra)
        return env

    def _seed(self):
        env = self._env()
        proc = subprocess.run(
            [self.python, "-m", "app.seed"],
            cwd=str(self.app_dir / "api"), env=env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120,
        )
        self.seed_output = proc.stdout + proc.stderr
        if proc.returncode != 0:
            raise RuntimeError("seed failed rc=%s\n%s" % (proc.returncode, self.seed_output))
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    self.seed_summary = json.loads(line)
                    break
                except json.JSONDecodeError:
                    pass
        fixture_path = self.data_dir / "gateway_transactions.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        transactions = fixture if isinstance(fixture, list) else fixture.get("transactions", [])
        self.gateway = GatewayState(GATEWAY_KEY, transactions)

    def _start_gateway(self):
        self.gateway_server, port = start_gateway_server(self.gateway)
        self.base_url_gateway = loopback_origin(port)

    def _start_api(self):
        self.api_port = free_port()
        self.base_url = loopback_origin(self.api_port)
        log_path = self.run_dir / ("api-%d.log" % self.api_port)
        log_file = open(log_path, "w", encoding="utf-8", errors="replace")
        env = self._env()
        self.api_proc = subprocess.Popen(
            [self.python, "-m", "uvicorn", "app.main:app", "--host", "::",
             "--port", str(self.api_port), "--log-level", "warning"],
            cwd=str(self.app_dir / "api"), env=env,
            stdout=log_file, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
        self._api_log_file = log_file
        deadline = time.time() + 45
        last_error = None
        while time.time() < deadline:
            if self.api_proc.poll() is not None:
                raise RuntimeError("api exited rc=%s early\n%s" % (self.api_proc.returncode, self._tail_api_log()))
            try:
                with urllib.request.urlopen(self.base_url + "/api/health", timeout=3) as resp:
                    if resp.status == 200:
                        break
            except Exception as exc:  # noqa: BLE001 - keep polling until deadline
                last_error = exc
                time.sleep(0.3)
        else:
            raise RuntimeError("api did not become healthy: %s\n%s" % (last_error, self._tail_api_log()))
        self.client = httpx.Client(base_url=self.base_url, timeout=300.0)

    def _stop_api(self):
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None
        if self.api_proc is not None and self.api_proc.poll() is None:
            try:
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(self.api_proc.pid)],
                        capture_output=True, timeout=30,
                    )
                else:
                    self.api_proc.terminate()
            except Exception:
                pass
            try:
                self.api_proc.wait(timeout=15)
            except Exception:
                try:
                    self.api_proc.kill()
                except Exception:
                    pass
        if self._api_log_file is not None:
            try:
                self._api_log_file.close()
            except Exception:
                pass
            self._api_log_file = None
        self.api_proc = None

    def restart_api(self):
        """Restart the API process against the same data directory."""
        self._stop_api()
        for attempt in range(3):
            try:
                self._start_api()
                return
            except RuntimeError:
                if attempt == 2:
                    raise
                self._stop_api()
                time.sleep(1.0)

    def _tail_api_log(self):
        try:
            return (self.run_dir / "api.log").read_text(encoding="utf-8", errors="replace")[-3000:]
        except OSError:
            return ""

    def _login_all(self):
        for role, (username, password) in ACCOUNTS.items():
            resp = self.client.post("/api/auth/login", json={"username": username, "password": password})
            if resp.status_code == 200:
                self.tokens[role] = resp.json()["token"]
            else:
                self.tokens[role] = None
                self.login_failure = (role, resp.status_code, resp.text[:300])

    def headers(self, role):
        token = self.tokens.get(role)
        if not token:
            raise RuntimeError("no token for role %s" % role)
        return auth_headers(token)

    def stop(self):
        self._stop_api()
        if self.gateway_server is not None:
            try:
                self.gateway_server.shutdown()
                self.gateway_server.server_close()
            except Exception:
                pass
            self.gateway_server = None
        keep = os.environ.get("IR_KEEP", "") not in ("", "0", "false")
        if not keep:
            shutil.rmtree(self.run_dir, ignore_errors=True)


# -- domain helper query functions ------------------------------------------

def list_transactions(app, role="cashier", **params):
    resp = app.client.get("/api/transactions", headers=app.headers(role), params=params)
    resp.raise_for_status()
    return resp.json()


def sync_transactions(app, role="accountant", **body):
    resp = app.client.post("/api/gateway/sync/transactions", headers=app.headers(role), json=body)
    return resp


def sync_statement(app, business_date, role="accountant"):
    return app.client.post(
        "/api/gateway/sync/statements", headers=app.headers(role),
        json={"businessDate": business_date},
    )


def get_recon(app, role="accountant", **params):
    resp = app.client.get("/api/reconciliations", headers=app.headers(role), params=params)
    resp.raise_for_status()
    return resp.json()


def get_recon_detail(app, lot_code, business_date, role="accountant"):
    resp = app.client.get(
        "/api/reconciliations/%s/%s" % (lot_code, business_date),
        headers=app.headers(role),
    )
    return resp


def post_decision(app, lot_code, business_date, payload, role="accountant"):
    return app.client.post(
        "/api/reconciliations/%s/%s/decisions" % (lot_code, business_date),
        headers=app.headers(role), json=payload,
    )


def get_audit(app, role="auditor", **params):
    resp = app.client.get("/api/audit", headers=app.headers(role), params=params)
    resp.raise_for_status()
    return resp.json()


def post_webhook(app, raw_body=None, body=None, timestamp=None, signature=None,
                 secret=None, headers_extra=None):
    if raw_body is None:
        raw_body = raw_json_bytes(body)
    ts = str(int(time.time()) if timestamp is None else timestamp)
    sig = sign_raw(WEBHOOK_SECRET if secret is None else secret, ts, raw_body)
    if signature is not None:
        sig = signature
    headers = {
        "Content-Type": "application/json",
        "X-Timestamp": ts,
        "X-Signature": sig,
    }
    if headers_extra:
        headers.update(headers_extra)
    return app.client.post("/webhooks/settlement", content=raw_body, headers=headers)


def txns_by_date(app, business_date, lot_code=None):
    params = {"businessDate": business_date, "limit": 1000}
    if lot_code:
        params["lotCode"] = lot_code
    return list_transactions(app, **params)


def expected_day_totals(transactions, lot_code, business_date):
    local_net = 0
    local_fee = 0
    count = 0
    for t in transactions:
        if t.get("lotCode") != lot_code:
            continue
        if business_date_of(t["occurredAt"]) != business_date:
            continue
        amount = int(t["amountFen"])
        fee = int(t.get("feeFen") or 0)
        if t.get("status", "SETTLED") == "SETTLED":
            sign = -1 if t.get("txnType") == "REFUND" else 1
            local_net += sign * amount
            # Local rows carry the signed fee directly: REFUND rows have a negative feeFen,
            # PAY rows a positive one (csv-format.md feeFen).
            local_fee += fee
            count += 1
    return {"netFen": local_net, "feeFen": local_fee, "count": count}
def expect(resp, status, what):
    """Assert an HTTP status with a readable expectation/actual message."""
    actual = resp.status_code
    body = resp.text[:500] if resp is not None else ""
    assert actual == status, "%s: 期望 HTTP %s，实际 HTTP %s；响应体: %s" % (what, status, actual, body)
    return resp
