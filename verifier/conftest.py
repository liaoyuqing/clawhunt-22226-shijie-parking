from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

WORKSPACE = Path(os.environ["SHIJIE_WS_DIR"]).resolve()
SEED_DATA = Path(os.environ["SHIJIE_SEED_DATA"]).resolve()
WEBHOOK_SECRET = "xiqiao-local-webhook-secret"
ACCOUNTS = {
    "cashier": ("shouyin_lin", "Cashier#2027"),
    "accountant": ("kuaiji_zhou", "Accountant#2027"),
    "auditor": ("shenji_qin", "Auditor#2027"),
    "admin": ("guanli_chen", "Admin#2027"),
}
ROLE_USERNAMES = {role: pair[0] for role, pair in ACCOUNTS.items()}


def free_port() -> int:
    sock = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    sock.bind(("::", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def loopback_origin(port: int) -> str:
    host = socket.inet_ntop(socket.AF_INET6, b"\x00" * 15 + b"\x01")
    return "http://[" + host + "]:" + str(port)


def wait_http(url: str, proc: subprocess.Popen | None = None, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    last_error = ""
    with httpx.Client(trust_env=False, timeout=2.0) as client:
        while time.time() < deadline:
            if proc is not None and proc.poll() is not None:
                output = ""
                try:
                    output = proc.stdout.read() if proc.stdout else ""
                except Exception:  # noqa: BLE001
                    output = ""
                raise RuntimeError("server exited early: " + str(proc.returncode) + "\n" + output)
            try:
                response = client.get(url)
                if response.status_code == 200:
                    return
                last_error = "status " + str(response.status_code)
            except Exception as exc:  # noqa: BLE001
                last_error = exc.__class__.__name__
            time.sleep(0.15)
    raise RuntimeError("server did not become healthy: " + url + " (" + last_error + ")")


def run_npm(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    command = '"' + npm + '" ' + " ".join(args)
    result = subprocess.run(
        command if os.name == "nt" else [npm] + args,
        cwd=str(cwd),
        shell=(os.name == "nt"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(
            "npm failed: " + command + "\n" + (result.stdout or "")[-3000:] + "\n" + (result.stderr or "")[-3000:]
        )
    return result


@pytest.fixture(scope="session")
def web_ready():
    if os.environ.get("SHIJIE_WEB_READY") == "1":
        return
    run_npm(["ci", "--no-audit", "--no-fund"], WORKSPACE / "web")
    run_npm(["run", "build"], WORKSPACE / "web")
    os.environ["SHIJIE_WEB_READY"] = "1"


@pytest.fixture(scope="session")
def gateway_server():
    import uvicorn

    import fake_gateway

    port = free_port()
    config = uvicorn.Config(
        fake_gateway.app, host="::", port=port, log_level="warning", access_log=False
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_url = loopback_origin(port)
    wait_http(base_url + "/health", timeout=20)
    yield {"base_url": base_url, "state": fake_gateway.state}
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def gateway(gateway_server):
    state = gateway_server["state"]
    state.reset(str(SEED_DATA / "gateway_transactions.json"), page_size=5)
    return gateway_server


class ApiHandle:
    def __init__(self, base_url: str, data_dir: Path, proc: subprocess.Popen, gateway_state):
        self.base_url = base_url
        self.data_dir = data_dir
        self.proc = proc
        self.gateway_state = gateway_state

    def client(self) -> httpx.Client:
        # Long-running batch sync (a full month = 90 lot-days) can exceed two minutes on a
        # busy machine; keep the client window generous so the harness never reports a
        # read timeout instead of the real assertion result.
        return httpx.Client(base_url=self.base_url, trust_env=False, timeout=300.0)


def stop_process_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=8)


@pytest.fixture
def api(tmp_path, gateway, web_ready):
    state = gateway["state"]
    data_dir = tmp_path / "data"
    shutil.copytree(SEED_DATA, data_dir)
    port = free_port()
    env = os.environ.copy()
    env.update(
        {
            "SHIJIE_DATA_DIR": str(data_dir),
            "SHIJIE_GATEWAY_BASE_URL": gateway["base_url"],
            "SHIJIE_GATEWAY_API_KEY": "xiqiao-local-key",
            "SHIJIE_WEBHOOK_SECRET": WEBHOOK_SECRET,
            "PYTHONPATH": str(WORKSPACE / "api"),
            "PYTHONUNBUFFERED": "1",
        }
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "::",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(WORKSPACE / "api"),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    base_url = loopback_origin(port)
    try:
        wait_http(base_url + "/api/health", proc, timeout=30)
    except Exception:
        proc.kill()
        raise
    handle = ApiHandle(base_url, data_dir, proc, state)
    yield handle
    stop_process_tree(proc)


@pytest.fixture
def tokens(api):
    result = {}
    with api.client() as client:
        for role, (username, password) in ACCOUNTS.items():
            response = client.post(
                "/api/auth/login", json={"username": username, "password": password}
            )
            assert response.status_code == 200, response.text
            result[role] = response.json()["token"]
    return result


def auth(token: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


def sync_day(client: httpx.Client, token: str, lot_code: str, business_date: str) -> dict:
    response = client.post(
        "/api/gateway/sync/transactions",
        headers=auth(token),
        json={"lotCode": lot_code, "businessDate": business_date},
    )
    assert response.status_code == 200, response.text
    return response.json()


def import_statement(client: httpx.Client, token: str, business_date: str) -> tuple[int, dict]:
    response = client.post(
        "/api/gateway/sync/statements",
        headers=auth(token),
        json={"businessDate": business_date},
    )
    try:
        body = response.json()
    except ValueError:
        body = {"raw": response.text}
    return response.status_code, body


def get_detail(client: httpx.Client, token: str, lot_code: str, business_date: str) -> dict:
    response = client.get(
        "/api/reconciliations/" + lot_code + "/" + business_date, headers=auth(token)
    )
    assert response.status_code == 200, response.text
    return response.json()


def sign_headers(raw: bytes, timestamp: int | None = None, secret: str = WEBHOOK_SECRET) -> dict[str, str]:
    stamp = str(int(time.time()) if timestamp is None else timestamp)
    signature = hmac.new(
        secret.encode("utf-8"), stamp.encode("utf-8") + b"." + raw, hashlib.sha256
    ).hexdigest()
    return {"X-Timestamp": stamp, "X-Signature": signature, "Content-Type": "application/json"}


def make_event(
    event_id: str,
    event_type: str,
    txn_id: str,
    lot_code: str,
    occurred_at: str,
    txn_type: str = "PAY",
    amount_fen: int = 2500,
    fee_fen: int = 15,
    status: str | None = None,
    memo: str = "verifier event",
) -> dict:
    if status is None:
        status = "AUTH" if event_type == "transaction.authorized" else "SETTLED"
    return {
        "eventId": event_id,
        "eventType": event_type,
        "occurredAt": occurred_at,
        "data": {
            "txnId": txn_id,
            "lotCode": lot_code,
            "txnType": txn_type,
            "amountFen": amount_fen,
            "feeFen": fee_fen,
            "occurredAt": occurred_at,
            "status": status,
            "memo": memo,
        },
    }


def post_event(
    client: httpx.Client,
    payload: dict,
    timestamp: int | None = None,
    headers: dict[str, str] | None = None,
    raw: bytes | None = None,
) -> httpx.Response:
    body = raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    final_headers = headers if headers is not None else sign_headers(body, timestamp)
    return client.post("/webhooks/settlement", content=body, headers=final_headers)


def find_txn(client: httpx.Client, token: str, txn_id: str) -> dict | None:
    offset = 0
    while True:
        response = client.get(
            "/api/transactions",
            headers=auth(token),
            params={"limit": 1000, "offset": offset},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        for item in payload["items"]:
            if item["txnId"] == txn_id:
                return item
        offset += 1000
        if offset >= payload["total"]:
            return None


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
        yield browser
        browser.close()
