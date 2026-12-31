"""Webhook, CSV statement import and reconciliation checks.

Sources: task R2.4-R2.7, R3.9-R3.11; signing.md; csv-format.md; openapi.yaml.
"""

from __future__ import annotations

import json
import time
from urllib.parse import urlparse

import httpx

from gateway_stub import statement_detail_from_txn as sd
from support import (ALL_DATES, GATEWAY_KEY, WEBHOOK_SECRET, build_event,
                     expect, get_audit, get_recon_detail, list_transactions,
                     post_decision, post_webhook, raw_json_bytes, sign_raw,
                     sync_statement, sync_transactions, txns_by_date)


def _fixture_txns_on(app, day):
    return [t for t in app.gateway.transactions if t["occurredAt"][:10] == day]


def test_webhook_signature_and_time_window(app):
    """HMAC-SHA256 over timestamp + '.' + raw body; 300s window; missing/invalid -> 401.
    Source: task R2.4; signing.md.
    """
    now = int(time.time())
    base = {"txnId": "WH-SIG-0001", "lotCode": "L02", "txnType": "PAY",
            "amountFen": 1500, "feeFen": 9, "occurredAt": "2027-04-15T09:00:00+08:00",
            "status": "SETTLED", "memo": "sig"}
    ev = build_event("EV-SIG-1", "transaction.settled", base, status="SETTLED", txn_type="PAY")
    raw = raw_json_bytes(ev)
    ts = str(now)
    good_sig = sign_raw(WEBHOOK_SECRET, ts, raw)

    # missing headers
    r = app.client.post("/webhooks/settlement", content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 401, "缺少签名头期望 401，实际 %s" % r.status_code
    # wrong signature
    r = app.client.post("/webhooks/settlement", content=raw, headers={
        "Content-Type": "application/json", "X-Timestamp": ts, "X-Signature": "0" * 64})
    assert r.status_code == 401, "错误签名期望 401，实际 %s" % r.status_code
    # corrupted body with signature of original raw body -> 401
    r = app.client.post("/webhooks/settlement", content=raw + b" ", headers={
        "Content-Type": "application/json", "X-Timestamp": ts, "X-Signature": good_sig})
    assert r.status_code == 401, "验签必须使用原始请求体字节，篡改后应 401，实际 %s" % r.status_code
    # non-numeric timestamp
    r = app.client.post("/webhooks/settlement", content=raw, headers={
        "Content-Type": "application/json", "X-Timestamp": "abc",
        "X-Signature": sign_raw(WEBHOOK_SECRET, "abc", raw)})
    assert r.status_code == 401, "非数字时间戳期望 401，实际 %s" % r.status_code

    # Fresh event for window boundary tests (avoid consuming EV-SIG-1)
    for i, delta in enumerate((-120, 120, -290, 290)):
        b = dict(base)
        b["txnId"] = "WH-WIN-%d" % i
        e = build_event("EV-WIN-%d" % i, "transaction.settled", b, status="SETTLED", txn_type="PAY")
        r = post_webhook(app, body=e, timestamp=int(time.time()) + delta)
        assert r.status_code == 200, "时间戳偏移 %+ds 在 300 秒窗口内期望 200，实际 %s（%s）" % (delta, r.status_code, r.text[:200])

    # Outside the 300-second window (use far-away timestamps to avoid clock drift).
    for delta in (-305, 305, -3600, 3600):
        b = dict(base)
        b["txnId"] = "WH-OUT-%d" % abs(delta)
        e = build_event("EV-OUT-%d" % abs(delta), "transaction.settled", b, status="SETTLED", txn_type="PAY")
        r = post_webhook(app, body=e, timestamp=int(time.time()) + delta)
        assert r.status_code == 401, "时间戳偏移 %+ds 超出 300 秒窗口期望 401，实际 %s（%s）" % (delta, r.status_code, r.text[:200])

    # Timestamp signed value must match header value (signature over ts string).
    b = dict(base); b["txnId"] = "WH-TS-SIGN-1"
    e = build_event("EV-TS-SIGN-1", "transaction.settled", b, status="SETTLED", txn_type="PAY")
    raw2 = raw_json_bytes(e)
    r = app.client.post("/webhooks/settlement", content=raw2, headers={
        "Content-Type": "application/json", "X-Timestamp": ts,
        "X-Signature": sign_raw(WEBHOOK_SECRET, str(now + 1), raw2)})
    assert r.status_code == 401, "签名中的时间戳与头不一致期望 401，实际 %s" % r.status_code


def test_webhook_event_id_dedupe_persists_across_restart(app):
    """Same eventId+same body returns old receipt; different body 409; dedupe survives restart.
    Source: task R2.4; signing.md; openapi /webhooks/settlement 200/409.
    """
    c = app.client
    txn = {"txnId": "WH-DUP-0001", "lotCode": "L03", "txnType": "PAY",
           "amountFen": 1000, "feeFen": 6, "occurredAt": "2027-04-16T09:00:00+08:00",
           "status": "SETTLED", "memo": "dup"}
    ev = build_event("EV-DUP-1", "transaction.settled", txn, status="SETTLED", txn_type="PAY")
    raw = raw_json_bytes(ev)
    r1 = post_webhook(app, raw_body=raw)
    expect(r1, 200, "首次回调")
    first = r1.json()
    assert first.get("accepted") is True, "首次回调 accepted 应为 true，实际 %r" % first

    rows = txns_by_date(app, "2027-04-16", lot_code="L03")
    count_after_first = sum(1 for t in rows["items"] if t["txnId"] == "WH-DUP-0001")
    assert count_after_first == 1, "首次回调后本地应恰有 1 条，实际 %s" % count_after_first

    # Same eventId, same raw body -> old receipt, no new row.
    r2 = post_webhook(app, raw_body=raw)
    expect(r2, 200, "同 eventId 同体重推")
    second = r2.json()
    for key in ("eventId", "txnId", "status", "accepted"):
        if key in first:
            assert second.get(key) == first.get(key), "重推回执 %s 应与首次一致: 首次 %r 重推 %r" % (key, first.get(key), second.get(key))
    rows = txns_by_date(app, "2027-04-16", lot_code="L03")
    count_after_dup = sum(1 for t in rows["items"] if t["txnId"] == "WH-DUP-0001")
    assert count_after_dup == 1, "同 eventId 同体重推不应重复落账，实际条数 %s" % count_after_dup

    # Same eventId, different body -> 409 event_conflict.
    altered = json.loads(raw.decode("utf-8"))
    altered["data"]["amountFen"] = 1001
    r3 = post_webhook(app, body=altered)
    assert r3.status_code == 409, "同 eventId 不同请求体期望 409，实际 %s（%s）" % (r3.status_code, r3.text[:300])
    detail = r3.json().get("detail")
    if isinstance(detail, dict):
        assert detail.get("code") == "event_conflict", "期望 detail.code=event_conflict，实际 %r" % detail.get("code")
    rows = txns_by_date(app, "2027-04-16", lot_code="L03")
    stored = [t for t in rows["items"] if t["txnId"] == "WH-DUP-0001"]
    assert len(stored) == 1 and stored[0]["amountFen"] == 1000, "冲突请求不得改账，实际 %r" % stored

    # Restart the API against the same DB: eventId dedupe and old receipt must persist.
    app.restart_api()
    r4 = post_webhook(app, raw_body=raw)
    expect(r4, 200, "重启后同 eventId 同体重推")
    r5 = post_webhook(app, body=altered)
    assert r5.status_code == 409, "重启后同 eventId 异体仍应 409，实际 %s" % r5.status_code
    rows = txns_by_date(app, "2027-04-16", lot_code="L03")
    assert sum(1 for t in rows["items"] if t["txnId"] == "WH-DUP-0001") == 1, "重启后重推不得产生重复流水"


def test_event_status_monotonic_auth_settled_refund(app):
    """SETTLED never downgraded by late AUTH; AUTH not counted; refund creates negative row.
    Source: task R2.5; signing.md 状态只进不退; openapi webhook description.
    """
    D = "2027-04-17"
    expect(sync_statement(app, D), 200, "先导入基线日结，确保后续回调会触发重算")
    tx = {"txnId": "WH-MONO-0001", "lotCode": "L02", "txnType": "PAY",
          "amountFen": 1800, "feeFen": 11, "occurredAt": D + "T08:10:00+08:00",
          "status": "AUTH", "memo": "out-of-order"}
    # AUTH arrives first
    r = post_webhook(app, body=build_event("EV-MONO-A", "transaction.authorized", tx, status="AUTH", txn_type="PAY"))
    expect(r, 200, "AUTH 事件")
    row = next((t for t in list_transactions(app, lotCode="L02", businessDate=D, limit=1000)["items"]
                if t["txnId"] == "WH-MONO-0001"), None)
    assert row is not None and row["status"] == "AUTH", "AUTH 事件后流水状态应为 AUTH，实际 %r" % row
    assert row.get("source") == "webhook" or row.get("source"), "回调流水应有来源标记"

    # AUTH must not be counted as settled locally: it shouldn't create a local_only diff.
    r = get_recon_detail(app, "L02", D)
    expect(r, 200, "读取 L02 对账明细")
    l02 = r.json()
    local_net_before = l02["localNetFen"]
    assert not any(d["txnId"] == "WH-MONO-0001" for d in l02["diffs"]), (
        "AUTH 流水不应进入对账差异: %r" % [d for d in l02["diffs"] if d["txnId"] == "WH-MONO-0001"])

    # SETTLED arrives, then a late AUTH with a fresh eventId arrives.
    r = post_webhook(app, body=build_event("EV-MONO-S", "transaction.settled", tx, status="SETTLED", txn_type="PAY"))
    expect(r, 200, "SETTLED 事件")
    row = next(t for t in list_transactions(app, lotCode="L02", businessDate=D, limit=1000)["items"]
               if t["txnId"] == "WH-MONO-0001")
    assert row["status"] == "SETTLED", "SETTLED 事件后状态应为 SETTLED，实际 %r" % row["status"]
    r = post_webhook(app, body=build_event("EV-MONO-LATE", "transaction.authorized", tx, status="AUTH", txn_type="PAY"))
    expect(r, 200, "迟到的 AUTH 事件应被接受但不回退状态")
    row = next(t for t in list_transactions(app, lotCode="L02", businessDate=D, limit=1000)["items"]
               if t["txnId"] == "WH-MONO-0001")
    assert row["status"] == "SETTLED", "迟到的 AUTH 不得把 SETTLED 改回 AUTH，实际 %r" % row["status"]

    # A refresh: local counts should include settled txn, and diff must reflect that no statement row exists.
    d = get_recon_detail(app, "L02", D).json()
    assert d["version"] > l02["version"], "回调落账后受影响营业日应对账重算（version 应增加）: before %s after %s" % (l02["version"], d["version"])
    assert d["localTxnCount"] == l02["localTxnCount"] + 1, "SETTLED 流水应计入本地笔数: before %s after %s" % (l02["localTxnCount"], d["localTxnCount"])
    assert any(diff["txnId"] == "WH-MONO-0001" and diff["diffType"] == "local_only" for diff in d["diffs"]), (
        "本地已结清但日结无该笔应产生 local_only 差异")

    # Refund webhook creates a negative flow.  Contract (signing.md 金额与手续费口径):
    # the server normalizes the fee by txnType -- PAY -> abs, REFUND -> -abs -- so a refund
    # event carrying feeFen=+7 must be stored as -7, and both signed amount and fee are negative.
    ref = {"txnId": "WH-REF-0001", "lotCode": "L02", "txnType": "REFUND",
           "amountFen": 600, "feeFen": 7, "occurredAt": D + "T09:10:00+08:00",
           "status": "SETTLED", "memo": "部分退款,原单WH-MONO-0001"}
    r = post_webhook(app, body=build_event("EV-REF-1", "transaction.refunded", ref, status="SETTLED", txn_type="REFUND"))
    expect(r, 200, "退款事件")
    rows = list_transactions(app, lotCode="L02", businessDate=D, txnType="REFUND", limit=1000)["items"]
    refund_row = next((t for t in rows if t["txnId"] == "WH-REF-0001"), None)
    assert refund_row is not None, "退款事件应新增负向流水"
    assert refund_row["signedAmountFen"] == -600, "退款带符号金额应为 -600，实际 %r" % refund_row["signedAmountFen"]
    assert refund_row["feeFen"] == -7, "退款手续费应按 txnType 归一为 -7（输入 +7），实际 %r" % refund_row["feeFen"]

    # Reconciliation after refund: gateway signed amount negative, diff local_only, sums consistent.
    d2 = get_recon_detail(app, "L02", D).json()
    diff = next((x for x in d2["diffs"] if x["txnId"] == "WH-REF-0001"), None)
    assert diff is not None and diff["diffType"] == "local_only" and diff["localSignedFen"] == -600, (
        "退款对账差异应为 local_only 且 localSignedFen=-600，实际 %r" % diff)
    assert d2["localNetFen"] == d["localNetFen"] - 600, "退款应使本地结清额减少 600: %s -> %s" % (d["localNetFen"], d2["localNetFen"])


def test_statement_csv_bom_crlf_quotes_signed_fen_and_version(app):
    """Statement CSV: BOM, CRLF, RFC4180 quotes/commas, signed fen, statementVersion.
    Source: task R2.6; csv-format.md; gateway-api.md settlement-files.
    """
    D = "2027-04-18"
    # The independent gateway double writes BOM+CRLF and quotes memos with comma/quote.
    rows = [
        {"lotCode": "L03", "txnId": "CSV-Q-0001", "txnType": "PAY",
         "occurredAt": D + "T09:00:00+08:00", "status": "SETTLED",
         "memo": '临停,"首小时",含逗号', "amountFen": 2500, "feeFen": 15},
        {"lotCode": "L03", "txnId": "CSV-R-0001", "txnType": "REFUND",
         "occurredAt": D + "T10:00:00+08:00", "status": "SETTLED",
         "memo": '部分退款,原单CSV-Q-0001', "amountFen": -1250, "feeFen": -7},
    ]
    app.gateway.set_statement(D, 4, rows=rows)
    v, payload = app.gateway.statement_payload(D)
    assert v == 4 and payload[:3] == b"\xef\xbb\xbf" and b'"' in payload and b"\r\n" in payload, (
        "网关替身夹具应输出 BOM/引号/CRLF")
    r = sync_statement(app, D)
    expect(r, 200, "导入带引号逗号的日结 CSV")
    body = r.json()
    assert body.get("applied") is True, "新版本应 applied=true，实际 %r" % body
    assert body.get("statementVersion") == 4, "statementVersion 应为 4，实际 %r" % body.get("statementVersion")
    assert body.get("rows") == 2, "DETAIL 行数应为 2，实际 %r" % body.get("rows")

    detail = get_recon_detail(app, "L03", D)
    expect(detail, 200, "读取 L03 日结对账明细")
    d = detail.json()
    assert d["statementVersion"] == 4, "落库 statementVersion 应为 4，实际 %r" % d["statementVersion"]
    assert d["gatewayTxnCount"] == 2, "网关笔数应为 2，实际 %r" % d["gatewayTxnCount"]
    assert d["gatewayNetFen"] == 2500 - 1250, "网关结清额应为 PAY 2500 + REFUND -1250 = 1250，实际 %r" % d["gatewayNetFen"]
    assert d["gatewayFeeFen"] == 15 - 7, "网关手续费应为 15 + (-7) = 8，实际 %r" % d["gatewayFeeFen"]
    diffs = {x["txnId"]: x for x in d["diffs"]}
    assert diffs.get("CSV-Q-0001", {}).get("gatewaySignedFen") == 2500, "PAY +2500 应解析正确: %r" % diffs.get("CSV-Q-0001")
    assert diffs.get("CSV-Q-0001", {}).get("gatewayFeeFen") == 15, "PAY 手续费 +15 应解析正确"
    assert diffs.get("CSV-R-0001", {}).get("gatewaySignedFen") == -1250, "REFUND -1250 应解析为负: %r" % diffs.get("CSV-R-0001")
    assert diffs.get("CSV-R-0001", {}).get("gatewayFeeFen") == -7, "REFUND 手续费 -7 应解析为负"


def test_statement_version_monotonic_and_idempotent(app):
    """Version only moves forward: same+same idempotent, same+different 409, older 409.
    Source: task R2.6, R3.9; csv-format.md; openapi /gateway/sync/statements.
    """
    D = "2027-04-19"
    base_rows = [sd(t) for t in _fixture_txns_on(app, D)]
    app.gateway.set_repeat_cursor("L01", D, False)
    app.gateway.set_statement(D, 3, rows=base_rows)
    r = sync_statement(app, D)
    expect(r, 200, "首次导入 v3")
    assert r.json()["statementVersion"] == 3

    # Same version, same content -> 200 idempotent, not re-applied.
    r = sync_statement(app, D)
    expect(r, 200, "同版本同内容再次导入应幂等 200")
    assert r.json().get("applied") is False, "同版同内容应 applied=false，实际 %r" % r.json()

    # Same version, different content -> 409.
    changed = [dict(x) for x in base_rows]
    changed[0] = dict(changed[0]); changed[0]["memo"] = "changed memo for same version"
    app.gateway.set_statement(D, 3, rows=changed)
    r = sync_statement(app, D)
    assert r.status_code == 409, "同版本异内容期望 409，实际 %s（%s）" % (r.status_code, r.text[:300])
    # Stored version unchanged.
    d = get_recon_detail(app, "L02", D).json()
    assert d["statementVersion"] == 3, "冲突导入不应改变已存版本，实际 %r" % d["statementVersion"]

    # Older version 2 -> 409 stale_statement_version.
    app.gateway.set_statement(D, 2, rows=base_rows)
    r = sync_statement(app, D)
    assert r.status_code == 409, "旧版本导入期望 409，实际 %s（%s）" % (r.status_code, r.text[:300])
    detail = r.json().get("detail") or {}
    assert detail.get("code") == "stale_statement_version", (
        "旧版导入期望 detail.code=stale_statement_version，实际 %r" % detail.get("code"))
    d = get_recon_detail(app, "L02", D).json()
    assert d["statementVersion"] == 3, "旧版导入不得回退 statementVersion，实际 %r" % d["statementVersion"]

    # Newer version 5 -> applied and recomputes all three lots of the business day.
    app.gateway.set_statement(D, 5, rows=base_rows)
    r = sync_statement(app, D)
    expect(r, 200, "导入更高版本 v5")
    body = r.json()
    assert body.get("applied") is True and body.get("statementVersion") == 5, "新版本应生效: %r" % body
    recomputed = {x["lotCode"] for x in body.get("recomputed", [])}
    assert recomputed == {"L01", "L02", "L03"}, "导入后应重算三个车场，实际 %r" % sorted(recomputed)
    for lot in ("L01", "L02", "L03"):
        dd = get_recon_detail(app, lot, D)
        expect(dd, 200, "重算后读取 %s 明细" % lot)
        assert dd.json()["statementVersion"] == 5, "%s 的 statementVersion 应更新为 5，实际 %r" % (lot, dd.json()["statementVersion"])


def test_statement_diff_types_and_signed_fen(app):
    """Diff classification: amount_mismatch (1 fen), fee_mismatch, type mismatch, missing_locally, local_only.
    Source: task R2.7; csv-format.md 解析要求.
    """
    D = "2027-04-20"
    rows = [sd(t) for t in _fixture_txns_on(app, D)]
    l01_pays = [x for x in rows if x["lotCode"] == "L01" and x["txnType"] == "PAY"]
    l02_pays = [x for x in rows if x["lotCode"] == "L02" and x["txnType"] == "PAY"]
    assert len(l01_pays) >= 4 and len(l02_pays) >= 1, "夹具应有足够 L01/L02 PAY 行"
    amount_txn = l01_pays[0]["txnId"]
    fee_txn = l01_pays[1]["txnId"]
    type_txn = l01_pays[2]["txnId"]
    drop_txn = l01_pays[3]["txnId"]
    for x in rows:
        if x["txnId"] == amount_txn:
            x["amountFen"] += 1  # exactly 1 fen difference -> amount_mismatch, never a pass by tolerance
        elif x["txnId"] == fee_txn:
            x["feeFen"] += 1  # 1 fen fee difference -> fee_mismatch
        elif x["txnId"] == type_txn:
            x["txnType"] = "REFUND"
            x["amountFen"] = -abs(x["amountFen"])
            x["feeFen"] = -abs(x["feeFen"])
    rows = [x for x in rows if x["txnId"] != drop_txn]  # local has it, statement lacks it -> local_only
    missing_txn = "GW-ONLY-0001"
    rows.append({"lotCode": "L02", "txnId": missing_txn, "txnType": "PAY",
                 "occurredAt": D + "T11:00:00+08:00", "status": "SETTLED",
                 "memo": "only in statement", "amountFen": 990, "feeFen": 5})
    app.gateway.set_statement(D, 6, rows=rows)
    r = sync_statement(app, D)
    expect(r, 200, "导入构造的差异日结")

    l01 = get_recon_detail(app, "L01", D).json()
    by_id = {x["diffKey"]: x for x in l01["diffs"]}
    assert by_id.get(amount_txn, {}).get("diffType") == "amount_mismatch", (
        "1 分金额差应记 amount_mismatch，实际 %r" % by_id.get(amount_txn))
    assert abs(by_id[amount_txn]["gatewaySignedFen"] - by_id[amount_txn]["localSignedFen"]) == 1, (
        "1 分差异必须保留在 signedFen 中，不得用浮点容差忽略")
    assert by_id.get(fee_txn, {}).get("diffType") == "fee_mismatch", (
        "手续费差 1 分应记 fee_mismatch，实际 %r" % by_id.get(fee_txn))
    assert by_id[fee_txn]["gatewayFeeFen"] - by_id[fee_txn]["localFeeFen"] == 1
    assert by_id.get(type_txn, {}).get("diffType") == "amount_mismatch", (
        "类型由 PAY 改为 REFUND 应记 amount_mismatch（类型/带符号金额不一致），实际 %r" % by_id.get(type_txn))
    assert by_id.get(drop_txn, {}).get("diffType") == "local_only", (
        "本地有日结无应记 local_only，实际 %r" % by_id.get(drop_txn))
    assert by_id[drop_txn]["gatewaySignedFen"] is None and by_id[drop_txn]["localSignedFen"] is not None

    l02 = get_recon_detail(app, "L01" if False else "L02", D).json()
    m = {x["diffKey"]: x for x in l02["diffs"]}
    assert m.get(missing_txn, {}).get("diffType") == "missing_locally", (
        "日结有本地无应记 missing_locally，实际 %r" % m.get(missing_txn))
    assert m[missing_txn]["localSignedFen"] is None and m[missing_txn]["gatewaySignedFen"] == 990

    # All three lots of the affected business day exist and have statementVersion=6.
    for lot in ("L01", "L02", "L03"):
        dd = get_recon_detail(app, lot, D)
        expect(dd, 200, "受影响营业日三车场均应有对账 (%s)" % lot)
        assert dd.json()["statementVersion"] == 6
