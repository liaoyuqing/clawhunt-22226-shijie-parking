from __future__ import annotations

from conftest import auth, get_detail, import_statement, sync_day
from fake_gateway import business_date_of


def test_full_sync_paginates_without_duplicates(api, tokens, gateway):
    state = gateway["state"]
    with api.client() as client:
        response = client.post(
            "/api/gateway/sync/transactions",
            headers=auth(tokens["accountant"]),
            json={"dateFrom": "2027-04-01", "dateTo": "2027-04-30"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["pulled"] == 1200
        assert body["inserted"] + body["updated"] == 1200
        assert body["gatewayRequests"] == body["pages"]
        txn_requests = [item for item in state.requests if item["path"] == "/v2/transactions"]
        assert len(txn_requests) == body["pages"]
        assert len(txn_requests) > 90
        assert len(txn_requests) < 600
        assert any(item["cursor"] for item in txn_requests)
        assert all(item["apiKey"] == "xiqiao-local-key" for item in txn_requests)
        page = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"limit": 1000, "offset": 0},
        ).json()
        assert page["total"] == 1200
        page_two = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"limit": 1000, "offset": 1000},
        ).json()
        ids = [item["txnId"] for item in page["items"]] + [item["txnId"] for item in page_two["items"]]
        assert len(ids) == 1200
        assert len(set(ids)) == 1200


def test_business_day_uses_utc_plus_8(api, tokens, gateway):
    state = gateway["state"]
    state.add(
        {
            "txnId": "XQVERIFY-EARLY-0001",
            "lotCode": "L02",
            "txnType": "PAY",
            "amountFen": 1234,
            "feeFen": 7,
            "occurredAt": "2027-04-02T02:30:00+08:00",
            "status": "SETTLED",
            "memo": "跨 UTC 日界",
        }
    )
    with api.client() as client:
        body = sync_day(client, tokens["accountant"], "L02", "2027-04-02")
        assert body["pulled"] >= 1
        april_two = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L02", "businessDate": "2027-04-02", "limit": 1000},
        ).json()
        found = [item for item in april_two["items"] if item["txnId"] == "XQVERIFY-EARLY-0001"]
        assert len(found) == 1, april_two["total"]
        assert found[0]["businessDate"] == "2027-04-02"
        april_one = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L02", "businessDate": "2027-04-01", "limit": 1000},
        ).json()
        assert all(item["txnId"] != "XQVERIFY-EARLY-0001" for item in april_one["items"])


def test_statement_bom_quotes_signed_fen_zero_diff(api, tokens, gateway):
    state = gateway["state"]
    day = "2027-04-05"
    day_rows = [row for row in state.records.values() if business_date_of(row["occurredAt"]) == day]
    assert any("," in (row.get("memo") or "") for row in day_rows)
    assert any(row["txnType"] == "REFUND" for row in day_rows)
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        assert body["applied"] is True
        assert body["statementVersion"] == 1
        assert body["rows"] == len(day_rows)
        assert len(body["recomputed"]) == 3
        listing = client.get(
            "/api/reconciliations",
            headers=auth(tokens["cashier"]),
            params={"businessDate": day},
        ).json()
        assert listing["total"] == 3
        expected: dict[str, dict] = {}
        for row in day_rows:
            signed = row["amountFen"] if row["txnType"] == "PAY" else -row["amountFen"]
            slot = expected.setdefault(row["lotCode"], {"net": 0, "fee": 0, "count": 0})
            slot["net"] += signed
            slot["fee"] += row["feeFen"]
            slot["count"] += 1
        for item in listing["items"]:
            slot = expected[item["lotCode"]]
            assert item["diffCount"] == 0, item
            assert item["localNetFen"] == slot["net"]
            assert item["gatewayNetFen"] == slot["net"]
            assert item["localFeeFen"] == slot["fee"]
            assert item["gatewayFeeFen"] == slot["fee"]
            assert item["localTxnCount"] == slot["count"]
            assert item["gatewayTxnCount"] == slot["count"]
        detail = get_detail(client, tokens["cashier"], "L01", day)
        assert detail["diffs"] == []
        assert detail["confirmedCount"] == 0


def test_statement_versions_only_move_forward(api, tokens, gateway):
    state = gateway["state"]
    day = "2027-04-05"
    target = state.rows_for("L01", day)[1]
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        first = get_detail(client, tokens["auditor"], "L01", day)
        assert first["statementVersion"] == 1
        assert first["diffCount"] == 0

        state.add({**target, "feeFen": target["feeFen"] + 1})
        state.set_version(day, 3)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        assert body["applied"] is True and body["statementVersion"] == 3
        third = get_detail(client, tokens["auditor"], "L01", day)
        assert third["statementVersion"] == 3
        assert third["version"] > first["version"]
        changed = [diff for diff in third["diffs"] if diff["txnId"] == target["txnId"]]
        assert len(changed) == 1
        assert changed[0]["diffType"] == "fee_mismatch"
        assert changed[0]["gatewayFeeFen"] == target["feeFen"] + 1
        assert changed[0]["localFeeFen"] == target["feeFen"]

        state.set_version(day, 2)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 409, body
        assert body["detail"]["code"] == "stale_statement_version"
        assert body["detail"]["currentVersion"] == 3
        after_stale = get_detail(client, tokens["auditor"], "L01", day)
        assert after_stale["statementVersion"] == 3
        assert after_stale["version"] == third["version"]
        assert after_stale["gatewayFeeFen"] == third["gatewayFeeFen"]

        state.set_version(day, 3)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        assert body["applied"] is False
        after_same = get_detail(client, tokens["auditor"], "L01", day)
        assert after_same["version"] == third["version"]
        assert after_same["diffs"] == third["diffs"]

        state.add(target)
        state.set_version(day, 4)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        assert body["applied"] is True and body["statementVersion"] == 4
        fourth = get_detail(client, tokens["auditor"], "L01", day)
        assert fourth["statementVersion"] == 4
        assert fourth["diffCount"] == 0
        assert fourth["version"] > third["version"]


def test_amount_mismatch_is_exact_to_one_fen(api, tokens, gateway):
    state = gateway["state"]
    day = "2027-04-06"
    target = state.rows_for("L03", day)[0]
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        baseline = get_detail(client, tokens["auditor"], "L03", day)
        assert baseline["diffCount"] == 0

        state.add({**target, "amountFen": target["amountFen"] + 1})
        state.set_version(day, 2)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        detail = get_detail(client, tokens["auditor"], "L03", day)
        changed = [diff for diff in detail["diffs"] if diff["txnId"] == target["txnId"]]
        assert len(changed) == 1
        assert changed[0]["diffType"] == "amount_mismatch"
        local_signed = target["amountFen"] if target["txnType"] == "PAY" else -target["amountFen"]
        gateway_signed = (
            target["amountFen"] + 1 if target["txnType"] == "PAY" else -(target["amountFen"] + 1)
        )
        assert changed[0]["localSignedFen"] == local_signed
        assert changed[0]["gatewaySignedFen"] == gateway_signed
        assert abs(changed[0]["gatewaySignedFen"] - changed[0]["localSignedFen"]) == 1
        direction = 1 if target["txnType"] == "PAY" else -1
        assert detail["gatewayNetFen"] - detail["localNetFen"] == direction


def test_repeated_cursor_terminates_without_loss_or_duplicates(api, tokens, gateway):
    state = gateway["state"]
    day = "2027-04-03"
    expected = state.rows_for("L01", day)
    assert len(expected) >= 10
    state.repeat_cursor = 2
    with api.client() as client:
        body = sync_day(client, tokens["accountant"], "L01", day)
        assert body["pulled"] == len(expected)
        listing = client.get(
            "/api/transactions",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L01", "businessDate": day, "limit": 1000},
        ).json()
        assert listing["total"] == len(expected)
        ids = [item["txnId"] for item in listing["items"]]
        assert len(ids) == len(set(ids))
        assert set(ids) == {row["txnId"] for row in expected}
