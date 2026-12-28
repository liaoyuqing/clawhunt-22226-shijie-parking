from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("shijie-data")
    os.environ["SHIJIE_DATA_DIR"] = str(data_dir)
    from app.seed import seed_reset

    seed_reset()
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def tokens(client):
    result = {}
    for username, password in (
        ("shouyin_lin", "Cashier#2027"),
        ("kuaiji_zhou", "Accountant#2027"),
        ("shenji_qin", "Auditor#2027"),
        ("guanli_chen", "Admin#2027"),
    ):
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        result[username] = response.json()["token"]
    return result


def auth(tokens, username="shouyin_lin"):
    return {"Authorization": "Bearer " + tokens[username]}
