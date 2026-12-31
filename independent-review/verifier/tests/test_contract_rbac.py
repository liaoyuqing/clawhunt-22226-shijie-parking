"""Contract, authentication and RBAC checks (task R3.12, openapi.yaml).

Every test only observes public HTTP responses.
"""

from __future__ import annotations

from support import ACCOUNTS, expect, post_decision, get_recon_detail


def test_health_login_shell_and_anonymous_401(app):
    """Health, login (bad/good), /auth/me and anonymous rejection.
    Source: openapi.yaml /health, /auth/login, /auth/me, security scheme.
    """
    c = app.client
    r = c.get("/api/health")
    expect(r, 200, "GET /api/health 应返回 200")
    assert r.json().get("status") == "ok", "期望 health.status=ok，实际 %r" % r.json().get("status")

    r = c.post("/api/auth/login", json={"username": ACCOUNTS["cashier"][0], "password": "wrong-password"})
    assert r.status_code == 401, "错误密码期望 401，实际 %s" % r.status_code

    for role, (username, _password) in ACCOUNTS.items():
        assert app.tokens.get(role), "四角色账号 %s 应可登录成功" % username
        me = c.get("/api/auth/me", headers=app.headers(role))
        expect(me, 200, "GET /api/auth/me(%s) 应返回 200" % role)
        body = me.json()
        assert body.get("username") == username, "期望 /auth/me username=%s，实际 %r" % (username, body.get("username"))
        assert body.get("role") == role, "期望 /auth/me role=%s，实际 %r" % (role, body.get("role"))

    for path in ("/api/lots", "/api/ledger/manual", "/api/transactions",
                 "/api/reconciliations", "/api/audit"):
        r = c.get(path)
        assert r.status_code == 401, "未登录访问 %s 期望 401，实际 %s" % (path, r.status_code)

    r = c.post("/api/ledger/manual", json={"lotCode": "L01", "businessDate": "2027-04-01", "kind": "cash", "amountFen": 100})
    assert r.status_code == 401, "未登录写手工台账期望 401，实际 %s" % r.status_code

    r = c.get("/")
    expect(r, 200, "API 应同源托管前端页面")
    assert "text/html" in r.headers.get("content-type", ""), "根路径期望 text/html，实际 %s" % r.headers.get("content-type")


def test_role_matrix_is_enforced_by_api(app):
    """Four-role permission matrix, enforced at the API layer.
    Source: task R3.12; openapi.yaml 403 descriptions.
    Roles: cashier 可读+登记手工台账; accountant/admin 可同步+确认;
           auditor 只读（含审计日志）不可写; cashier 读审计日志 403.
    """
    c = app.client
    D = "2027-04-28"
    # Prepare one reconciliation with a diff so decisions can be exercised.
    app.gateway.set_statement(D, 2, rows=[
        {"lotCode": "L02", "txnId": "RBAC-GW-1", "txnType": "PAY",
         "occurredAt": D + "T10:00:00+08:00", "status": "SETTLED",
         "memo": "rbac", "amountFen": 1100, "feeFen": 6},
    ])
    expect(c.post("/api/gateway/sync/statements", headers=app.headers("accountant"),
                  json={"businessDate": D}), 200, "会计导入日结用于权限矩阵准备")
    detail = get_recon_detail(app, "L02", D)
    expect(detail, 200, "读取准备的对账明细")
    detail_json = detail.json()
    diff_key = detail_json["diffs"][0]["diffKey"]
    version = detail_json["version"]

    for role in ("cashier", "accountant", "auditor", "admin"):
        r = get_recon_detail(app, "L02", D, role=role)
        expect(r, 200, "全部角色可读对账明细 (%s)" % role)

    expectations = {
        # endpoint: (method, expected status per role)
        "sync_txns": {"cashier": 403, "auditor": 403, "accountant": 200, "admin": 200},
        "sync_statements": {"cashier": 403, "auditor": 403, "accountant": 200, "admin": 200},
        "manual_write": {"cashier": 201, "accountant": 201, "admin": 201, "auditor": 403},
        "audit_read": {"cashier": 403, "accountant": 200, "auditor": 200, "admin": 200},
    }
    for role in ("cashier", "auditor", "accountant", "admin"):
        h = app.headers(role)
        r = c.post("/api/gateway/sync/transactions", headers=h,
                   json={"lotCode": "L01", "businessDate": "2027-04-29"})
        assert r.status_code == expectations["sync_txns"][role], (
            "角色 %s 同步流水期望 %s，实际 %s；响应: %s" % (role, expectations["sync_txns"][role], r.status_code, r.text[:300]))
        r = c.post("/api/gateway/sync/statements", headers=h, json={"businessDate": "2027-04-29"})
        assert r.status_code == expectations["sync_statements"][role], (
            "角色 %s 导入日结期望 %s，实际 %s；响应: %s" % (role, expectations["sync_statements"][role], r.status_code, r.text[:300]))
        r = c.post("/api/ledger/manual", headers=h,
                   json={"lotCode": "L03", "businessDate": D, "kind": "cash", "amountFen": 500, "note": "rbac-" + role})
        assert r.status_code == expectations["manual_write"][role], (
            "角色 %s 登记手工台账期望 %s，实际 %s；响应: %s" % (role, expectations["manual_write"][role], r.status_code, r.text[:300]))
        r = c.get("/api/audit", headers=h)
        assert r.status_code == expectations["audit_read"][role], (
            "角色 %s 读审计日志期望 %s，实际 %s；响应: %s" % (role, expectations["audit_read"][role], r.status_code, r.text[:300]))
        for path in ("/api/lots", "/api/ledger/manual", "/api/transactions", "/api/reconciliations"):
            rr = c.get(path, headers=h)
            expect(rr, 200, "角色 %s 应可读 %s" % (role, path))

    # Decision endpoint: cashier/auditor forbidden, accountant/admin allowed.
    for role in ("cashier", "auditor"):
        r = post_decision(app, "L02", D, {"diffKey": diff_key, "decision": "CONFIRMED", "version": version}, role=role)
        assert r.status_code == 403, "角色 %s 确认对账期望 403，实际 %s；响应: %s" % (role, r.status_code, r.text[:300])

    r = post_decision(app, "L02", D, {"diffKey": diff_key, "decision": "CONFIRMED", "version": version}, role="admin")
    expect(r, 200, "管理员应可确认对账")
    new_version = r.json().get("version")
    assert new_version == version + 1, "管理员确认后期望 version %s，实际 %r" % (version + 1, new_version)
    # accountant still able on a second diff item if present
    detail_after = get_recon_detail(app, "L02", D).json()
    remaining = [d for d in detail_after.get("diffs", []) if d.get("decision") is None]
    if remaining:
        r = post_decision(app, "L02", D, {"diffKey": remaining[0]["diffKey"], "decision": "WRITTEN_OFF",
                                          "version": detail_after["version"]}, role="accountant")
        expect(r, 200, "会计应可核销对账")
        assert r.json().get("version") == detail_after["version"] + 1, "会计核销后期望 version+1"
