from __future__ import annotations

import json
import time

from conftest import (
    auth,
    find_txn,
    get_detail,
    import_statement,
    make_event,
    post_event,
    sign_headers,
)


def total_transactions(client, token: str) -> int:
    response = client.get("/api/transactions", headers=auth(token), params={"limit": 1})
    assert response.status_code == 200, response.text
    return response.json()["total"]


def test_hmac_window_and_replay(api, tokens):
    with api.client() as client:
        before = total_transactions(client, tokens["auditor"])
        event = make_event(
            "evt-verify-hmac-1",
            "transaction.settled",
            "XQVERIFY-HOOK-0001",
            "L03",
            "2027-04-07T10:00:00+08:00",
            amount_fen=3100,
            fee_fen=18,
        )
        raw = json.dumps(event, ensure_ascii=False).encode("utf-8")
        good = post_event(client, event, raw=raw)
        assert good.status_code == 200, good.text
        receipt = good.json()
        assert receipt["accepted"] is True
        assert receipt["applied"] is True
        assert receipt["txnId"] == "XQVERIFY-HOOK-0001"
        assert total_transactions(client, tokens["auditor"]) == before + 1

        headers = sign_headers(raw)
        tampered = raw.replace(b"3100", b"9900")
        bad = post_event(client, event, raw=tampered, headers=headers)
        assert bad.status_code == 401, bad.text
        assert client.post("/webhooks/settlement", content=raw).status_code == 401
        stale_headers = sign_headers(raw, timestamp=int(time.time()) - 360)
        assert post_event(client, event, raw=raw, headers=stale_headers).status_code == 401
        future_headers = sign_headers(raw, timestamp=int(time.time()) + 360)
        assert post_event(client, event, raw=raw, headers=future_headers).status_code == 401

        replay = post_event(client, event, raw=raw)
        assert replay.status_code == 200, replay.text
        assert replay.json() == receipt
        assert total_transactions(client, tokens["auditor"]) == before + 1
        stored = find_txn(client, tokens["auditor"], "XQVERIFY-HOOK-0001")
        assert stored is not None
        assert stored["amountFen"] == 3100
        assert stored["status"] == "SETTLED"


def test_same_event_id_different_body_is_rejected(api, tokens):
    event = make_event(
        "evt-verify-conflict-1",
        "transaction.settled",
        "XQVERIFY-HOOK-0002",
        "L03",
        "2027-04-07T11:00:00+08:00",
        amount_fen=2500,
        fee_fen=15,
    )
    with api.client() as client:
        before = total_transactions(client, tokens["auditor"])
        first = post_event(client, event)
        assert first.status_code == 200, first.text
        changed = json.loads(json.dumps(event))
        changed["data"]["amountFen"] = 2600
        conflict = post_event(client, changed)
        assert conflict.status_code == 409, conflict.text
        assert conflict.json()["detail"]["code"] == "event_conflict"
        stored = find_txn(client, tokens["auditor"], "XQVERIFY-HOOK-0002")
        assert stored is not None
        assert stored["amountFen"] == 2500
        assert total_transactions(client, tokens["auditor"]) == before + 1


def test_out_of_order_events_never_downgrade(api, tokens, gateway):
    day = "2027-04-07"
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        baseline = get_detail(client, tokens["cashier"], "L01", day)
        assert baseline["diffCount"] == 0

        settled = make_event(
            "evt-verify-ooo-1",
            "transaction.settled",
            "XQVERIFY-OOO-0001",
            "L01",
            day + "T11:00:00+08:00",
            amount_fen=2000,
            fee_fen=12,
        )
        first = post_event(client, settled)
        assert first.status_code == 200, first.text
        late_auth = make_event(
            "evt-verify-ooo-2",
            "transaction.authorized",
            "XQVERIFY-OOO-0001",
            "L01",
            day + "T11:00:00+08:00",
            amount_fen=2000,
            fee_fen=12,
        )
        second = post_event(client, late_auth)
        assert second.status_code == 200, second.text
        stored = find_txn(client, tokens["auditor"], "XQVERIFY-OOO-0001")
        assert stored is not None
        assert stored["status"] == "SETTLED"
        assert stored["amountFen"] == 2000

        auth_only = make_event(
            "evt-verify-auth-1",
            "transaction.authorized",
            "XQVERIFY-AUTH-0001",
            "L01",
            day + "T12:00:00+08:00",
            amount_fen=4000,
            fee_fen=24,
        )
        third = post_event(client, auth_only)
        assert third.status_code == 200, third.text
        auth_row = find_txn(client, tokens["auditor"], "XQVERIFY-AUTH-0001")
        assert auth_row is not None
        assert auth_row["status"] == "AUTH"

        detail = get_detail(client, tokens["cashier"], "L01", day)
        local_only = [diff for diff in detail["diffs"] if diff["txnId"] == "XQVERIFY-OOO-0001"]
        assert len(local_only) == 1
        assert local_only[0]["diffType"] == "local_only"
        assert local_only[0]["localSignedFen"] == 2000
        assert all(diff["txnId"] != "XQVERIFY-AUTH-0001" for diff in detail["diffs"])
        assert detail["localNetFen"] == baseline["localNetFen"] + 2000
        assert detail["localTxnCount"] == baseline["localTxnCount"] + 1
        assert detail["gatewayNetFen"] == baseline["gatewayNetFen"]


def test_partial_refund_is_negative_and_recomputes(api, tokens, gateway):
    state = gateway["state"]
    day = "2027-04-08"
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        baseline = get_detail(client, tokens["cashier"], "L01", day)
        assert baseline["diffCount"] == 0

        refund = make_event(
            "evt-verify-refund-1",
            "transaction.refunded",
            "XQVERIFY-REFUND-0001",
            "L01",
            day + "T13:00:00+08:00",
            txn_type="REFUND",
            amount_fen=333,
            fee_fen=-2,
        )
        response = post_event(client, refund)
        assert response.status_code == 200, response.text
        stored = find_txn(client, tokens["auditor"], "XQVERIFY-REFUND-0001")
        assert stored is not None
        assert stored["signedAmountFen"] == -333
        assert stored["txnType"] == "REFUND"

        detail = get_detail(client, tokens["cashier"], "L01", day)
        found = [diff for diff in detail["diffs"] if diff["txnId"] == "XQVERIFY-REFUND-0001"]
        assert len(found) == 1
        assert found[0]["diffType"] == "local_only"
        assert found[0]["localSignedFen"] == -333
        assert detail["localNetFen"] == baseline["localNetFen"] - 333
        assert detail["localFeeFen"] == baseline["localFeeFen"] - 2

        state.add(
            {
                "txnId": "XQVERIFY-REFUND-0001",
                "lotCode": "L01",
                "txnType": "REFUND",
                "amountFen": 333,
                "feeFen": -2,
                "occurredAt": day + "T13:00:00+08:00",
                "status": "SETTLED",
                "memo": "部分退款",
            }
        )
        state.set_version(day, 2)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        cleared = get_detail(client, tokens["cashier"], "L01", day)
        assert cleared["diffCount"] == 0
        assert cleared["localNetFen"] == cleared["gatewayNetFen"] == baseline["localNetFen"] - 333
        assert cleared["localFeeFen"] == cleared["gatewayFeeFen"] == baseline["localFeeFen"] - 2


def test_recompute_keeps_manual_decision_and_audit(api, tokens, gateway):
    state = gateway["state"]
    day = "2027-04-09"
    only_id = "XQVERIFY-ONLY-0001"
    state.add(
        {
            "txnId": only_id,
            "lotCode": "L01",
            "txnType": "PAY",
            "amountFen": 1800,
            "feeFen": 10,
            "occurredAt": day + "T09:30:00+08:00",
            "status": "SETTLED",
            "memo": "仅日结有",
        }
    )
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        detail = get_detail(client, tokens["accountant"], "L01", day)
        found = [diff for diff in detail["diffs"] if diff["txnId"] == only_id]
        assert len(found) == 1
        assert found[0]["diffType"] == "missing_locally"
        decided = client.post(
            "/api/reconciliations/L01/" + day + "/decisions",
            headers=auth(tokens["accountant"]),
            json={
                "diffKey": only_id,
                "decision": "CONFIRMED",
                "comment": "与网关核对后确认",
                "version": detail["version"],
            },
        )
        assert decided.status_code == 200, decided.text
        confirmed = decided.json()
        assert confirmed["version"] == detail["version"] + 1
        assert confirmed["confirmedCount"] == 1
        chosen = [diff for diff in confirmed["diffs"] if diff["txnId"] == only_id][0]
        assert chosen["decision"]["decision"] == "CONFIRMED"

        late_id = "XQVERIFY-LATE-0002"
        state.add(
            {
                "txnId": late_id,
                "lotCode": "L01",
                "txnType": "PAY",
                "amountFen": 999,
                "feeFen": 5,
                "occurredAt": day + "T21:00:00+08:00",
                "status": "SETTLED",
                "memo": "迟到修订",
            }
        )
        state.set_version(day, 2)
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body
        recomputed = get_detail(client, tokens["cashier"], "L01", day)
        assert recomputed["statementVersion"] == 2
        assert recomputed["version"] > confirmed["version"]
        kept = [diff for diff in recomputed["diffs"] if diff["txnId"] == only_id]
        assert len(kept) == 1
        assert kept[0]["decision"] is not None
        assert kept[0]["decision"]["decision"] == "CONFIRMED"
        assert kept[0]["decision"]["decidedBy"] == "kuaiji_zhou"
        assert any(diff["txnId"] == late_id for diff in recomputed["diffs"])
        assert recomputed["confirmedCount"] == 1

        audit = client.get(
            "/api/audit",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L01", "businessDate": day},
        ).json()
        actions = [item["action"] for item in audit["items"]]
        assert "decision.confirmed" in actions
        assert "reconcile.recomputed" in actions
        entries = [item for item in audit["items"] if item["action"] == "decision.confirmed"]
        assert len(entries) == 1
        assert entries[0]["diffKey"] == only_id
        assert entries[0]["actor"] == "kuaiji_zhou"
        assert json.loads(entries[0]["detail"])["versionAfter"] == confirmed["version"]
