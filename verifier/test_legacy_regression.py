from __future__ import annotations

from conftest import (
    auth,
    get_detail,
    import_statement,
    make_event,
    post_event,
    sync_day,
)


def test_manual_ledger_survives_sync_statement_and_webhook(api, tokens):
    day = "2027-04-12"
    with api.client() as client:
        before = client.get("/api/ledger/manual", headers=auth(tokens["cashier"])).json()
        assert before["total"] == 90
        l01_cash_before = client.get(
            "/api/ledger/manual",
            headers=auth(tokens["cashier"]),
            params={"lotCode": "L01", "kind": "cash"},
        ).json()
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        sync_day(client, tokens["accountant"], "L01", day)
        event = make_event(
            "evt-verify-reg-1",
            "transaction.settled",
            "XQVERIFY-REG-0001",
            "L01",
            day + "T10:00:00+08:00",
        )
        assert post_event(client, event).status_code == 200
        detail = get_detail(client, tokens["cashier"], "L01", day)
        assert any(diff["txnId"] == "XQVERIFY-REG-0001" for diff in detail["diffs"])
        after = client.get("/api/ledger/manual", headers=auth(tokens["cashier"])).json()
        assert after == before
        l01_cash_after = client.get(
            "/api/ledger/manual",
            headers=auth(tokens["cashier"]),
            params={"lotCode": "L01", "kind": "cash"},
        ).json()
        assert l01_cash_after == l01_cash_before


def test_manual_entry_filters_and_transaction_filters(api, tokens):
    with api.client() as client:
        created = client.post(
            "/api/ledger/manual",
            headers=auth(tokens["cashier"]),
            json={
                "lotCode": "L02",
                "businessDate": "2027-04-30",
                "kind": "monthly_card",
                "amountFen": 34500,
                "note": "月卡补差登记",
            },
        )
        assert created.status_code == 201, created.text
        item = created.json()["item"]
        assert item["amountFen"] == 34500
        assert item["kind"] == "monthly_card"
        listed = client.get(
            "/api/ledger/manual",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L02", "businessDate": "2027-04-30", "kind": "monthly_card"},
        ).json()
        assert any(row["id"] == item["id"] for row in listed["items"])
        assert all(
            row["lotCode"] == "L02" and row["businessDate"] == "2027-04-30" and row["kind"] == "monthly_card"
            for row in listed["items"]
        )
        refunds = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"txnType": "REFUND", "limit": 20},
        ).json()
        assert refunds["total"] > 0
        assert all(item["signedAmountFen"] < 0 and item["amountFen"] > 0 for item in refunds["items"])
        day_one = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"businessDate": "2027-04-01", "limit": 100},
        ).json()
        assert day_one["total"] == 40
        lots = client.get("/api/lots", headers=auth(tokens["cashier"])).json()
        assert [lot["code"] for lot in lots["items"]] == ["L01", "L02", "L03"]
