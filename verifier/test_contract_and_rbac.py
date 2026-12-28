from __future__ import annotations

from conftest import ACCOUNTS, ROLE_USERNAMES, auth


def test_health_login_and_anonymous_guard(api, tokens):
    with api.client() as client:
        assert client.get("/api/health").json()["status"] == "ok"
        bad = client.post(
            "/api/auth/login", json={"username": "shouyin_lin", "password": "not-the-password"}
        )
        assert bad.status_code == 401
        assert client.get("/api/lots").status_code == 401
        assert client.get("/api/reconciliations").status_code == 401
        anonymous = client.post(
            "/api/reconciliations/L01/2027-04-01/decisions",
            json={"diffKey": "x", "decision": "CONFIRMED", "version": 1},
        )
        assert anonymous.status_code == 401
        for role in ACCOUNTS:
            me = client.get("/api/auth/me", headers=auth(tokens[role]))
            assert me.status_code == 200
            assert me.json()["role"] == role
            assert me.json()["username"] == ROLE_USERNAMES[role]


def test_role_matrix_enforced_by_api(api, tokens):
    with api.client() as client:
        listed = client.get("/api/reconciliations", headers=auth(tokens["cashier"]))
        assert listed.status_code == 200
        assert client.get("/api/reconciliations", headers=auth(tokens["auditor"])).status_code == 200
        assert client.get("/api/audit", headers=auth(tokens["cashier"])).status_code == 403
        assert client.get("/api/audit", headers=auth(tokens["auditor"])).status_code == 200
        assert client.get("/api/audit", headers=auth(tokens["accountant"])).status_code == 200
        assert client.get("/api/audit", headers=auth(tokens["admin"])).status_code == 200

        decision_body = {
            "diffKey": "DOES-NOT-MATTER",
            "decision": "CONFIRMED",
            "comment": "",
            "version": 1,
        }
        for role in ("cashier", "auditor"):
            denied = client.post(
                "/api/reconciliations/L01/2027-04-01/decisions",
                headers=auth(tokens[role]),
                json=decision_body,
            )
            assert denied.status_code == 403, (role, denied.text)
            denied_sync = client.post(
                "/api/gateway/sync/transactions",
                headers=auth(tokens[role]),
                json={"lotCode": "L01", "businessDate": "2027-04-01"},
            )
            assert denied_sync.status_code == 403, (role, denied_sync.text)
            denied_statement = client.post(
                "/api/gateway/sync/statements",
                headers=auth(tokens[role]),
                json={"businessDate": "2027-04-01"},
            )
            assert denied_statement.status_code == 403, (role, denied_statement.text)

        manual = {
            "lotCode": "L01",
            "businessDate": "2027-04-01",
            "kind": "cash",
            "amountFen": 100,
            "note": "权限矩阵演练",
        }
        assert client.post("/api/ledger/manual", headers=auth(tokens["cashier"]), json=manual).status_code == 201
        assert client.post("/api/ledger/manual", headers=auth(tokens["accountant"]), json=manual).status_code == 201
        assert client.post("/api/ledger/manual", headers=auth(tokens["auditor"]), json=manual).status_code == 403
