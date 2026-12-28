from __future__ import annotations

from conftest import auth


def test_health_and_login(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    bad = client.post("/api/auth/login", json={"username": "shouyin_lin", "password": "wrong-pass"})
    assert bad.status_code == 401
    good = client.post("/api/auth/login", json={"username": "shouyin_lin", "password": "Cashier#2027"})
    assert good.status_code == 200
    body = good.json()
    assert body["user"]["role"] == "cashier"
    me = client.get("/api/auth/me", headers={"Authorization": "Bearer " + body["token"]})
    assert me.status_code == 200
    assert me.json()["username"] == "shouyin_lin"
    anonymous = client.get("/api/lots")
    assert anonymous.status_code == 401


def test_old_manual_ledger_is_preserved(client, tokens):
    lots = client.get("/api/lots", headers=auth(tokens))
    assert lots.status_code == 200
    assert len(lots.json()["items"]) == 3
    listed = client.get("/api/ledger/manual", headers=auth(tokens))
    assert listed.status_code == 200
    assert listed.json()["total"] == 90
    kinds = {item["kind"] for item in listed.json()["items"]}
    assert kinds == {"cash", "monthly_card"}
    filtered = client.get("/api/ledger/manual?kind=cash&lotCode=L02", headers=auth(tokens))
    assert filtered.status_code == 200
    assert all(item["kind"] == "cash" and item["lotCode"] == "L02" for item in filtered.json()["items"])


def test_cashier_can_register_manual_entry(client, tokens):
    created = client.post(
        "/api/ledger/manual",
        headers=auth(tokens, "shouyin_lin"),
        json={
            "lotCode": "L03",
            "businessDate": "2027-04-30",
            "kind": "cash",
            "amountFen": 1500,
            "note": "旧日结台补录",
        },
    )
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    assert item["amountFen"] == 1500
    assert item["createdBy"] == "shouyin_lin"
    again = client.get("/api/ledger/manual?lotCode=L03&businessDate=2027-04-30&kind=cash", headers=auth(tokens))
    assert any(row["id"] == item["id"] for row in again.json()["items"])
    invalid = client.post(
        "/api/ledger/manual",
        headers=auth(tokens, "shouyin_lin"),
        json={"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash", "amountFen": 0},
    )
    assert invalid.status_code == 422


def test_seeded_transactions_and_filters(client, tokens):
    everything = client.get("/api/transactions?limit=1", headers=auth(tokens))
    assert everything.status_code == 200
    assert everything.json()["total"] == 1200
    sample = everything.json()["items"][0]
    assert isinstance(sample["amountFen"], int)
    assert sample["signedAmountFen"] == (sample["amountFen"] if sample["txnType"] == "PAY" else -sample["amountFen"])
    refunds = client.get("/api/transactions?txnType=REFUND&limit=5", headers=auth(tokens))
    assert refunds.status_code == 200
    assert refunds.json()["total"] > 0
    assert all(item["signedAmountFen"] < 0 for item in refunds.json()["items"])
    april = client.get("/api/transactions?businessDate=2027-04-01&limit=100", headers=auth(tokens))
    assert april.status_code == 200
    assert april.json()["total"] == 40
