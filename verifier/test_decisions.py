from __future__ import annotations

import threading

from conftest import auth, get_detail, import_statement


def prepare_diff(api, tokens, day: str) -> tuple[str, dict]:
    txn_id = "XQVERIFY-DIFF-" + day.replace("-", "")
    api.gateway_state.add(
        {
            "txnId": txn_id,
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
        assert any(diff["txnId"] == txn_id for diff in detail["diffs"])
    return txn_id, detail


def test_decision_version_role_and_conflict_payload(api, tokens):
    day = "2027-04-10"
    txn_id, detail = prepare_diff(api, tokens, day)
    url = "/api/reconciliations/L01/" + day + "/decisions"
    body = {"diffKey": txn_id, "decision": "CONFIRMED", "comment": "核对后确认", "version": detail["version"]}
    with api.client() as client:
        for role in ("cashier", "auditor"):
            denied = client.post(url, headers=auth(tokens[role]), json=body)
            assert denied.status_code == 403, (role, denied.text)

        missing = client.post(
            url,
            headers=auth(tokens["accountant"]),
            json={"diffKey": txn_id, "decision": "CONFIRMED", "comment": ""},
        )
        assert missing.status_code in (409, 422), missing.text

        stale = client.post(
            url,
            headers=auth(tokens["accountant"]),
            json={**body, "version": detail["version"] + 7},
        )
        assert stale.status_code == 409, stale.text
        payload = stale.json()["detail"]
        assert payload["code"] == "version_conflict"
        assert payload["current"]["version"] == detail["version"]
        assert any(diff["diffKey"] == txn_id for diff in payload["current"]["diffs"])

        confirmed = client.post(url, headers=auth(tokens["accountant"]), json=body)
        assert confirmed.status_code == 200, confirmed.text
        updated = confirmed.json()
        assert updated["version"] == detail["version"] + 1
        assert updated["confirmedCount"] == 1
        assert updated["openDiffCount"] == updated["diffCount"] - 1
        chosen = [diff for diff in updated["diffs"] if diff["diffKey"] == txn_id][0]
        assert chosen["decision"]["decision"] == "CONFIRMED"
        assert chosen["decision"]["decidedBy"] == "kuaiji_zhou"
        assert chosen["decision"]["comment"] == "核对后确认"

        written_off = client.post(
            url,
            headers=auth(tokens["accountant"]),
            json={**body, "decision": "WRITTEN_OFF", "comment": "人工核销", "version": updated["version"]},
        )
        assert written_off.status_code == 200, written_off.text
        after = written_off.json()
        assert after["version"] == updated["version"] + 1
        assert after["confirmedCount"] == 0
        assert after["writtenOffCount"] == 1
        chosen = [diff for diff in after["diffs"] if diff["diffKey"] == txn_id][0]
        assert chosen["decision"]["decision"] == "WRITTEN_OFF"

        replay = client.post(url, headers=auth(tokens["accountant"]), json=body)
        assert replay.status_code == 409
        audit = client.get(
            "/api/audit",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L01", "businessDate": day},
        ).json()
        decision_actions = [item["action"] for item in audit["items"] if item["action"].startswith("decision.")]
        assert sorted(decision_actions) == ["decision.confirmed", "decision.written_off"]


def test_two_accountants_same_version_one_wins(api, tokens):
    day = "2027-04-11"
    txn_id, detail = prepare_diff(api, tokens, day)
    url = "/api/reconciliations/L01/" + day + "/decisions"
    version = detail["version"]
    results: list[tuple[int, dict]] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def worker(decision: str, comment: str) -> None:
        with api.client() as client:
            barrier.wait(timeout=15)
            response = client.post(
                url,
                headers=auth(tokens["accountant"]),
                json={
                    "diffKey": txn_id,
                    "decision": decision,
                    "comment": comment,
                    "version": version,
                },
            )
            with lock:
                results.append((response.status_code, response.json()))

    threads = [
        threading.Thread(target=worker, args=("CONFIRMED", "甲会计")),
        threading.Thread(target=worker, args=("WRITTEN_OFF", "乙会计")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert len(results) == 2, results
    statuses = sorted(code for code, _ in results)
    assert statuses == [200, 409], results
    winner = [body for code, body in results if code == 200][0]
    loser = [body for code, body in results if code == 409][0]
    assert winner["version"] == version + 1
    assert loser["detail"]["code"] == "version_conflict"
    assert loser["detail"]["current"]["version"] == version + 1
    winner_decision = [d for d in winner["diffs"] if d["diffKey"] == txn_id][0]["decision"]
    loser_decision = [d for d in loser["detail"]["current"]["diffs"] if d["diffKey"] == txn_id][0]["decision"]
    assert winner_decision["decision"] == loser_decision["decision"]

    with api.client() as client:
        final = get_detail(client, tokens["auditor"], "L01", day)
        assert final["version"] == version + 1
        target = [d for d in final["diffs"] if d["diffKey"] == txn_id][0]
        assert target["decision"]["decision"] == winner_decision["decision"]
        assert final["confirmedCount"] + final["writtenOffCount"] == 1
        audit = client.get(
            "/api/audit",
            headers=auth(tokens["auditor"]),
            params={"lotCode": "L01", "businessDate": day},
        ).json()
        decision_entries = [
            item
            for item in audit["items"]
            if item["action"].startswith("decision.") and item["diffKey"] == txn_id
        ]
        assert len(decision_entries) == 1


def test_unknown_diff_and_reconciliation_are_not_found(api, tokens):
    with api.client() as client:
        missing = client.post(
            "/api/reconciliations/L01/2027-04-20/decisions",
            headers=auth(tokens["accountant"]),
            json={"diffKey": "nope", "decision": "CONFIRMED", "comment": "", "version": 1},
        )
        assert missing.status_code == 404
        absent = client.get("/api/reconciliations/L01/2027-04-20", headers=auth(tokens["auditor"]))
        assert absent.status_code == 404
