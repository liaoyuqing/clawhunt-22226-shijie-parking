"""Legacy cash/monthly-card manual ledger regression tests.

Sources: task R1.3, R2.8, R3.4; initial-workspace README; openapi /ledger/manual.
"""

from __future__ import annotations

from support import (expect, get_recon_detail, list_transactions, sync_statement,
                     sync_transactions)


def test_seed_shape_and_manual_ledger_baseline(app):
    """Seed shape: 3 lots, 90 manual ledger rows, 1200 transactions; cash/monthly_card kinds and filters.
    Source: env.md 种子输出约定; task R1.3/R3.4; initial README.
    """
    c = app.client
    r = c.get("/api/lots", headers=app.headers("cashier"))
    expect(r, 200, "GET /api/lots")
    lots = r.json()["items"]
    assert len(lots) == 3, "应有 3 个车场，实际 %s" % len(lots)
    assert {x["code"] for x in lots} == {"L01", "L02", "L03"}, "车场编码应为 L01/L02/L03，实际 %r" % [x["code"] for x in lots]

    r = c.get("/api/transactions?limit=1", headers=app.headers("cashier"))
    expect(r, 200, "GET /api/transactions")
    assert r.json()["total"] == 1200, "种子流水总数应为 1200，实际 %s" % r.json()["total"]
    assert list_transactions(app, txnType="REFUND", limit=1)["total"] == 150, "种子 REFUND 应为 150"
    assert list_transactions(app, txnType="PAY", limit=1)["total"] == 1050, "种子 PAY 应为 1050"

    r = c.get("/api/ledger/manual", headers=app.headers("cashier"))
    expect(r, 200, "GET /api/ledger/manual")
    manual = r.json()
    assert manual["total"] == 90, "种子手工台账应为 90 条，实际 %s" % manual["total"]
    assert {x["kind"] for x in manual["items"]} == {"cash", "monthly_card"}, (
        "手工台账类型应仅含 cash/monthly_card，实际 %r" % {x["kind"] for x in manual["items"]})

    cash_l02 = c.get("/api/ledger/manual?kind=cash&lotCode=L02", headers=app.headers("cashier"))
    expect(cash_l02, 200, "手工台账组合过滤")
    assert cash_l02.json()["items"] and all(x["kind"] == "cash" and x["lotCode"] == "L02" for x in cash_l02.json()["items"]), (
        "kind+lotCode 过滤应精确")
    by_date = c.get("/api/ledger/manual?businessDate=2027-04-01", headers=app.headers("cashier"))
    assert by_date.json()["items"] and all(x["businessDate"] == "2027-04-01" for x in by_date.json()["items"]), (
        "businessDate 过滤应精确")
    ranged = c.get("/api/ledger/manual?dateFrom=2027-04-01&dateTo=2027-04-03", headers=app.headers("cashier"))
    assert ranged.json()["items"] and all("2027-04-01" <= x["businessDate"] <= "2027-04-03" for x in ranged.json()["items"]), (
        "dateFrom/dateTo 过滤应生效")


def test_manual_ledger_registration_and_validation(app):
    """Cashier registers manual entries; invalid payloads rejected; audit user cannot write.
    Source: task R1.3/R3.12; openapi POST /ledger/manual 201/403/422.
    """
    c = app.client
    before = c.get("/api/ledger/manual", headers=app.headers("cashier")).json()["total"]
    created = c.post("/api/ledger/manual", headers=app.headers("cashier"),
                     json={"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash",
                           "amountFen": 1500, "note": "补录现金"})
    assert created.status_code == 201, "收银登记手工台账期望 201，实际 %s（%s）" % (created.status_code, created.text[:300])
    item = created.json()["item"]
    assert item["amountFen"] == 1500 and item["createdBy"] == "shouyin_lin" and item["lotCode"] == "L03", (
        "返回记录字段不符: %r" % item)
    after = c.get("/api/ledger/manual", headers=app.headers("cashier")).json()
    assert after["total"] == before + 1, "登记后总数应 +1: %s -> %s" % (before, after["total"])
    assert any(x["id"] == item["id"] for x in after["items"]), "新记录应出现在台账中"
    filtered = c.get("/api/ledger/manual?lotCode=L03&businessDate=2027-04-30&kind=cash",
                     headers=app.headers("cashier")).json()["items"]
    assert any(x["id"] == item["id"] for x in filtered), "新记录应可被车场/日期/类型过滤命中"

    # monthly_card registration by accountant and admin as well
    for role in ("accountant", "admin"):
        rr = c.post("/api/ledger/manual", headers=app.headers(role),
                    json={"lotCode": "L01", "businessDate": "2027-04-30", "kind": "monthly_card",
                          "amountFen": 42000, "note": "月卡-" + role})
        assert rr.status_code == 201, "%s 登记月卡期望 201，实际 %s" % (role, rr.status_code)

    # invalid amounts/kinds/payloads
    for payload in (
        {"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash", "amountFen": 0},
        {"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash", "amountFen": -5},
        {"lotCode": "L03", "businessDate": "2027-04-30", "kind": "wechat", "amountFen": 10},
        {"lotCode": "L03", "businessDate": "not-a-date", "kind": "cash", "amountFen": 10},
        {"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash", "amountFen": 10, "note": "x" * 201},
    ):
        rr = c.post("/api/ledger/manual", headers=app.headers("cashier"), json=payload)
        assert rr.status_code == 422, "非法载荷期望 422，载荷 %r 实际 %s（%s）" % (payload, rr.status_code, rr.text[:200])

    # auditor cannot submit
    rr = c.post("/api/ledger/manual", headers=app.headers("auditor"),
                json={"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash", "amountFen": 100})
    assert rr.status_code == 403, "审计登记手工台账期望 403，实际 %s" % rr.status_code
    total_after = c.get("/api/ledger/manual", headers=app.headers("cashier")).json()["total"]
    assert total_after == before + 3, "只有成功登记的三条应计入总数，实际 %s" % total_after


def test_legacy_data_survives_sync_statement_and_recompute(app):
    """Old manual ledger, seeded transactions and filters survive sync/statement/recompute.
    Source: task R2.8, R3.4; round-3 feedback '旧功能仍正常'.
    """
    c = app.client
    D = "2027-04-26"
    # Add a manual entry that must survive all payment-side activity.
    created = c.post("/api/ledger/manual", headers=app.headers("cashier"),
                     json={"lotCode": "L02", "businessDate": "2027-04-26", "kind": "monthly_card",
                           "amountFen": 43210, "note": "回归保留检查"})
    expect(created, 201, "登记一条手工台账")
    entry_id = created.json()["item"]["id"]

    expect(sync_transactions(app, lotCode="L02", businessDate=D), 200, "同步 L02 日流水")
    expect(sync_statement(app, D), 200, "导入 D 日日结并重算")
    # Trigger a decision + newer statement recompute too.
    detail = get_recon_detail(app, "L02", D).json()
    app.gateway.set_statement(D, 2, rows=[])
    expect(sync_statement(app, D), 200, "再次导入更新版本并重算")

    manual = c.get("/api/ledger/manual", headers=app.headers("cashier")).json()
    assert manual["total"] == 91, "手工台账总数应为 91（90 种子 + 1 新登记），实际 %s" % manual["total"]
    assert any(x["id"] == entry_id for x in manual["items"]), "新登记的手工台账不得丢失"
    by_kind = c.get("/api/ledger/manual?kind=monthly_card&lotCode=L02", headers=app.headers("cashier")).json()
    assert any(x["id"] == entry_id for x in by_kind["items"]), "手工台账过滤仍应命中新记录"

    # Seeded transactions survive and still sum to 1200 (no duplicate, no loss).
    all_tx = list_transactions(app, limit=1000)
    assert all_tx["total"] == 1200, "同步/重算后流水总数仍应 1200，实际 %s" % all_tx["total"]
    assert list_transactions(app, txnType="REFUND")["total"] == 150, "退款过滤后仍应 150"
    assert list_transactions(app, businessDate="2027-04-01")["total"] == 40, "旧日过滤后仍应 40"
    # Reconcile a day with only statement rows: unrelated lots unaffected in legacy data
    assert list_transactions(app, lotCode="L01")["total"] == 420, "L01 全部流水仍应 420"

    # Audit log reflects activity (auditor can read; admin/accountant too)
    audit = c.get("/api/audit", headers=app.headers("auditor"))
    expect(audit, 200, "审计只读可看全部审计日志")
    actions = {str(x.get("action")) for x in audit.json()["items"]}
    assert any("statement" in a for a in actions) or any("reconcil" in a for a in actions), (
        "审计日志应含日结/重算动作，实际 %r" % actions)
    assert all({"at", "actor", "action"} <= set(x.keys()) for x in audit.json()["items"]), "审计记录应含时间/操作者/动作"
