"""Manual decisions, version conflicts, concurrency, recompute-preserves-decisions, audit.

Sources: task R3.10, R3.11; openapi /reconciliations/{lot}/{date}/decisions, /audit.
"""

from __future__ import annotations

import concurrent.futures as cf
import json

import httpx

from support import (expect, get_audit, get_recon, get_recon_detail, post_decision,
                     sync_statement, txns_by_date)


def _prepare_day_with_diff(app, day, lot="L02"):
    """Create a statement whose only L02 row is an unknown gateway txn -> missing_locally diff."""
    gw_only = {"lotCode": lot, "txnId": "DEC-ONLY-" + day[-2:], "txnType": "PAY",
               "occurredAt": day + "T10:00:00+08:00", "status": "SETTLED",
               "memo": "decision fixture", "amountFen": 1234, "feeFen": 7}
    app.gateway.set_statement(day, 2, rows=[gw_only])
    expect(sync_statement(app, day), 200, "导入并重算 %s" % day)
    detail = get_recon_detail(app, lot, day)
    expect(detail, 200, "读取 %s/%s 明细" % (lot, day))
    d = detail.json()
    target = next(x for x in d["diffs"] if x["diffKey"] == gw_only["txnId"])
    return d, target


def test_decision_version_required_and_conflict_returns_current(app):
    """Decision must carry current version; mismatch -> 409 detail.code=version_conflict + detail.current; success version+1.
    Source: task R3.10; openapi decisions 409.
    """
    D = "2027-04-21"
    d, target = _prepare_day_with_diff(app, D)
    key = target["diffKey"]
    v0 = d["version"]

    # Missing version -> 422 (required by contract)
    r = post_decision(app, "L02", D, {"diffKey": key, "decision": "CONFIRMED"})
    assert r.status_code == 422, "缺少 version 期望 422，实际 %s（%s）" % (r.status_code, r.text[:300])

    # Wrong version -> 409 with detail.code=version_conflict and detail.current latest detail
    r = post_decision(app, "L02", D, {"diffKey": key, "decision": "CONFIRMED", "version": v0 + 99})
    assert r.status_code == 409, "版本不符期望 409，实际 %s（%s）" % (r.status_code, r.text[:300])
    body = r.json()
    detail = body.get("detail") or {}
    assert detail.get("code") == "version_conflict", "期望 detail.code=version_conflict，实际 %r" % detail.get("code")
    current = detail.get("current")
    assert isinstance(current, dict), "409 响应必须携带 detail.current 最新对账明细，实际 %r" % (type(current),)
    for field in ("lotCode", "businessDate", "version", "diffs", "diffCount", "statementVersion"):
        assert field in current, "detail.current 缺字段 %s: %r" % (field, list(current)[:20])
    assert current["version"] == v0, "detail.current.version 应为当前最新 %s，实际 %r" % (v0, current["version"])
    assert current["lotCode"] == "L02" and current["businessDate"] == D

    # Correct version -> 200, version+1, decision recorded.
    r = post_decision(app, "L02", D, {"diffKey": key, "decision": "CONFIRMED", "comment": "核对无误", "version": v0})
    expect(r, 200, "正确版本确认")
    after = r.json()
    assert after["version"] == v0 + 1, "确认成功后期望 version=%s，实际 %r" % (v0 + 1, after["version"])
    decided = next((x for x in after["diffs"] if x["diffKey"] == key), None)
    assert decided is not None and decided["decision"], "确认后差异应带 decision 对象，实际 %r" % decided
    assert decided["decision"]["decision"] == "CONFIRMED", "decision 应为 CONFIRMED，实际 %r" % decided["decision"]
    assert decided["decision"]["decidedBy"] == "kuaiji_zhou", "decidedBy 应为操作者，实际 %r" % decided["decision"].get("decidedBy")
    assert after["confirmedCount"] >= 1, "confirmedCount 应 >=1"
    assert any(x.get("diffKey") == key for x in after.get("decisions", [])), "decisions 列表应包含该决定"

    # Old version again -> 409 with current showing new version and decision.
    r = post_decision(app, "L02", D, {"diffKey": key, "decision": "WRITTEN_OFF", "version": v0})
    assert r.status_code == 409, "用已过期版本再次确认期望 409，实际 %s" % r.status_code
    cur = (r.json().get("detail") or {}).get("current") or {}
    assert cur.get("version") == v0 + 1, "冲突响应 current.version 应为最新 %s，实际 %r" % (v0 + 1, cur.get("version"))
    assert any((x.get("decision") or {}).get("decision") == "CONFIRMED" for x in cur.get("diffs", [])), (
        "冲突响应 current 应包含已确认状态")

    # Unknown diffKey with current version -> 404
    r = post_decision(app, "L02", D, {"diffKey": "NO-SUCH-DIFF", "decision": "CONFIRMED", "version": after["version"]})
    assert r.status_code == 404, "不存在的差异键期望 404，实际 %s（%s）" % (r.status_code, r.text[:200])


def test_concurrent_two_accountants_one_wins_one_409(app):
    """Two concurrent decisions with the same version: exactly one 200 and one 409; no lost update.
    Source: task R3.10 (并发两会计一成一败); openapi decisions.
    """
    D = "2027-04-22"
    d, target = _prepare_day_with_diff(app, D)
    payload = {"diffKey": target["diffKey"], "decision": "CONFIRMED", "comment": "race", "version": d["version"]}
    url = "/api/reconciliations/L02/%s/decisions" % D

    def call(role):
        headers = app.headers(role)
        with httpx.Client(base_url=app.base_url, timeout=90.0) as client:
            try:
                r = client.post(url, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                return 0, "transport error: %r" % (exc,)
            return r.status_code, r.text[:4000]

    with cf.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(call, "accountant")
        f2 = pool.submit(call, "admin")
        results = [f1.result(), f2.result()]

    statuses = sorted(r[0] for r in results)
    assert statuses == [200, 409], "两会计并发确认期望恰好 [200, 409]，实际 %r；响应: %r" % (statuses, results)
    loser = next(r for r in results if r[0] == 409)
    try:
        loser_body = json.loads(loser[1])
    except json.JSONDecodeError:
        raise AssertionError("失败方 409 响应不是完整 JSON（可能被截断）: %r" % loser[1][:400])
    assert (loser_body.get("detail") or {}).get("code") == "version_conflict", "失败方应为 version_conflict"

    final = get_recon_detail(app, "L02", D).json()
    assert final["version"] == d["version"] + 1, "并发后版本应只加 1，实际 %r" % final["version"]
    assert final["confirmedCount"] == 1, "应恰好 1 条确认，实际 %r" % final["confirmedCount"]
    decision_rows = [x for x in get_audit(app, businessDate=D)["items"]
                     if "decision" in str(x.get("action", "")) and x.get("diffKey") == target["diffKey"]]
    assert len(decision_rows) == 1, "并发下应只写一条人工决定审计，实际 %d 条: %r" % (len(decision_rows), decision_rows)


def test_recompute_preserves_decisions_and_writes_audit_including_recompute(app):
    """Recompute after a newer statement version keeps decisions and writes an audit trail.
    Source: task R3.11; openapi sync/statements description; /audit.
    """
    D = "2027-04-23"
    d, target = _prepare_day_with_diff(app, D)
    key = target["diffKey"]
    r = post_decision(app, "L02", D, {"diffKey": key, "decision": "WRITTEN_OFF", "comment": "核销", "version": d["version"]})
    expect(r, 200, "核销差异")
    after_decision = r.json()
    assert after_decision["version"] == d["version"] + 1
    assert after_decision["writtenOffCount"] >= 1

    audit_before = get_audit(app, businessDate=D)["items"]
    decision_audit = [x for x in audit_before if "decision" in str(x.get("action", "")) and x.get("diffKey") == key]
    assert decision_audit, "确认/核销应写审计日志，实际 action 列表: %r" % [x.get("action") for x in audit_before]
    assert any(x.get("actor") == "kuaiji_zhou" for x in decision_audit), "审计应记录操作者"
    assert all(x.get("at") for x in decision_audit), "审计应记录时间"

    # Newer statement version arrives: same target still exists as diff -> recompute runs.
    gw_only = {"lotCode": "L02", "txnId": "DEC-ONLY-" + D[-2:], "txnType": "PAY",
               "occurredAt": D + "T10:00:00+08:00", "status": "SETTLED",
               "memo": "decision fixture", "amountFen": 1234, "feeFen": 7}
    app.gateway.set_statement(D, 3, rows=[gw_only])
    expect(sync_statement(app, D), 200, "导入更高版本日结触发重算")

    refreshed = get_recon_detail(app, "L02", D).json()
    kept = next((x for x in refreshed["diffs"] if x["diffKey"] == key), None)
    assert kept is not None, "重算后原差异应仍存在"
    assert kept.get("decision") and kept["decision"]["decision"] == "WRITTEN_OFF", (
        "重算不得清除人工核销决定，实际 %r" % kept.get("decision"))
    assert refreshed["writtenOffCount"] >= 1, "重算后 writtenOffCount 应保留"
    assert refreshed["version"] > after_decision["version"], "重算后对账版本应继续前进"

    audit_after = get_audit(app, businessDate=D)["items"]
    assert len(audit_after) >= len(audit_before), "审计日志不应减少"
    recompute_rows = [x for x in audit_after if "recomput" in str(x.get("action", "")) or "重算" in str(x.get("action", ""))]
    assert recompute_rows, "重算应写审计日志，实际 action 列表: %r" % sorted({str(x.get("action")) for x in audit_after})
    assert any(x.get("businessDate") == D for x in recompute_rows), "重算审计应关联营业日"
    # Audit endpoint filters
    filtered = get_audit(app, businessDate=D, action=recompute_rows[0]["action"])
    assert filtered["items"] and all(x["action"] == recompute_rows[0]["action"] for x in filtered["items"]), (
        "GET /api/audit?action=... 应过滤动作")
    assert all(x["businessDate"] == D for x in get_audit(app, businessDate=D)["items"]), (
        "GET /api/audit?businessDate=... 应过滤营业日")


def test_reconciliations_list_filters_and_summary_consistency(app):
    """Reconciliation list filters by lotCode/businessDate/diffType; summary fields agree with detail.
    Source: task R2.8, openapi /reconciliations.
    """
    D1, D2 = "2027-04-24", "2027-04-25"
    # D1: L02 missing_locally; D2: nothing imported so not listed until synced.
    app.gateway.set_statement(D1, 2, rows=[{"lotCode": "L02", "txnId": "LIST-GW-1", "txnType": "PAY",
                                            "occurredAt": D1 + "T09:00:00+08:00", "status": "SETTLED",
                                            "memo": "list", "amountFen": 990, "feeFen": 5}])
    expect(sync_statement(app, D1), 200, "导入 D1 日结")
    expect(sync_statement(app, D2), 200, "导入 D2 日结")

    all_items = get_recon(app)
    assert all_items["total"] == len(all_items["items"]), "total 应等于 items 长度"
    dates = {x["businessDate"] for x in all_items["items"]}
    assert D1 in dates and D2 in dates, "列表应包含已导入的两天"
    lot_dates = {(x["lotCode"], x["businessDate"]) for x in all_items["items"]}
    assert ("L01", D1) in lot_dates and ("L02", D1) in lot_dates and ("L03", D1) in lot_dates, "一天应有三车场"

    by_lot = get_recon(app, lotCode="L02")
    assert by_lot["items"] and all(x["lotCode"] == "L02" for x in by_lot["items"]), "lotCode 过滤失效"
    by_date = get_recon(app, businessDate=D1)
    assert by_date["items"] and all(x["businessDate"] == D1 for x in by_date["items"]), "businessDate 过滤失效"
    by_type = get_recon(app, diffType="missing_locally")
    assert by_type["items"] and all("missing_locally" in x.get("diffTypes", []) for x in by_type["items"]), (
        "diffType 过滤失效: %r" % [(x["lotCode"], x["diffTypes"]) for x in by_type["items"]])
    ranged = get_recon(app, dateFrom=D1, dateTo=D1)
    assert ranged["items"] and all(x["businessDate"] == D1 for x in ranged["items"]), "dateFrom/dateTo 过滤失效"

    # Summary <-> detail consistency for one row
    summary = next(x for x in all_items["items"] if x["lotCode"] == "L02" and x["businessDate"] == D1)
    detail = get_recon_detail(app, "L02", D1).json()
    for field in ("statementVersion", "version", "localTxnCount", "gatewayTxnCount", "localNetFen",
                  "gatewayNetFen", "localFeeFen", "gatewayFeeFen", "diffCount", "openDiffCount",
                  "confirmedCount", "writtenOffCount"):
        assert summary[field] == detail[field], "列表 %s=%r 与明细 %s=%r 不一致" % (field, summary[field], field, detail[field])
    assert summary["diffCount"] == len(detail["diffs"]), "diffCount 应等于 diffs 数"
    assert summary["diffCount"] == summary["openDiffCount"] + summary["confirmedCount"] + summary["writtenOffCount"], (
        "diffCount 应等于待处理+已确认+已核销")

    # Counts vs actual local rows for that lot/day
    local_rows = [t for t in txns_by_date(app, D1, lot_code="L02")["items"] if t.get("status", "SETTLED") == "SETTLED"]
    assert detail["localTxnCount"] == len(local_rows), (
        "localTxnCount=%s 应与本地已结清流水数 %s 一致" % (detail["localTxnCount"], len(local_rows)))
    net = sum(t["signedAmountFen"] for t in local_rows)
    # Local rows carry the signed fee directly (PAY fee positive, REFUND fee negative).
    fee = sum(t["feeFen"] for t in local_rows)
    assert detail["localNetFen"] == net, "localNetFen 期望 %s，实际 %s" % (net, detail["localNetFen"])
    assert detail["localFeeFen"] == fee, "localFeeFen 期望 %s，实际 %s" % (fee, detail["localFeeFen"])
