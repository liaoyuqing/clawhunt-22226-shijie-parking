"""Transaction ingestion checks (task R1; gateway-api.md; openapi /gateway/sync/transactions).

Only public HTTP + gateway request observation is used.
"""

from __future__ import annotations

import time

import httpx

from support import (GATEWAY_KEY, expect, list_transactions, raw_json_bytes,
                     sync_transactions, txns_by_date)


def test_pagination_follows_all_pages(app):
    """Follow nextCursor to the end: 40 rows of a day must all be pulled.
    Source: task R1.1; gateway-api.md nextCursor; openapi sync description.
    """
    D = "2027-04-03"
    app.gateway.set_page_size(7)
    app.gateway.reset_requests()
    r = sync_transactions(app, lotCode="L01", businessDate=D)
    expect(r, 200, "L01 2027-04-03 同步")
    body = r.json()
    expected_rows = sum(1 for t in app.gateway.transactions
                        if t["lotCode"] == "L01" and t["occurredAt"].startswith(D))
    assert expected_rows == 14, "夹具中 L01 %s 应有 14 条（实际 %s）" % (D, expected_rows)
    assert body.get("pulled") == expected_rows, "期望 pulled=%s，实际 %r" % (expected_rows, body.get("pulled"))
    assert body.get("pages", 0) >= 2, "分页大小 7 拉 14 条至少 2 页，实际 pages=%r" % body.get("pages")
    reqs = app.gateway.requests_for("/v2/transactions", lotCode="L01", businessDate=D)
    assert len(reqs) >= 2, "网关应被请求至少 2 次（首页+后续页），实际 %s 次" % len(reqs)
    assert any(q["cursor"] for q in reqs[1:]), "后续请求必须携带 nextCursor，实际 %r" % [q["cursor"] for q in reqs]
    local = txns_by_date(app, D, lot_code="L01")
    ids = {t["txnId"] for t in local["items"]}
    expected_ids = {t["txnId"] for t in app.gateway.transactions
                    if t["lotCode"] == "L01" and t["occurredAt"].startswith(D)}
    assert expected_ids <= ids, "分页拉取后缺单: 缺 %s" % sorted(expected_ids - ids)[:5]


def test_repeated_cursor_is_bounded(app):
    """A gateway that repeats the same cursor must not loop forever or lose rows.
    Source: task R1.1; gateway-api.md '游标可能被网关重复给出...在游标未前进时停止'.
    """
    D = "2027-04-04"
    app.gateway.set_page_size(5)
    app.gateway.set_repeat_cursor("L02", D, True)
    app.gateway.reset_requests()
    started = time.time()
    try:
        r = sync_transactions(app, lotCode="L02", businessDate=D)
    finally:
        app.gateway.set_repeat_cursor("L02", D, False)
    elapsed = time.time() - started
    assert elapsed < 30, "重复游标同步耗时 %.1f 秒，疑似死循环" % elapsed
    expect(r, 200, "重复游标下同步应有界收敛")
    body = r.json()
    reqs = app.gateway.requests_for("/v2/transactions", lotCode="L02", businessDate=D)
    expected_count = sum(1 for t in app.gateway.transactions if t["lotCode"] == "L02" and t["occurredAt"].startswith(D))
    assert expected_count == 13, "夹具 L02 %s 应有 13 条（实际 %s）" % (D, expected_count)
    assert body.get("pulled") == expected_count, "期望 pulled=%s，实际 %r" % (expected_count, body.get("pulled"))
    assert len(reqs) <= 20, "重复游标下网关请求应有限（期望 <= 20），实际 %s 次: %r" % (len(reqs), [q["cursor"] for q in reqs])
    # every distinct cursor should not appear unboundedly
    cursors = [q["cursor"] for q in reqs]
    assert cursors.count(None) == 1, "首页应只请求一次（cursor=None 出现 %s 次）" % cursors.count(None)
    local = txns_by_date(app, D, lot_code="L02")
    assert local["total"] >= expected_count, "重复游标后本地应有至少 %s 条，实际 %s" % (expected_count, local["total"])


def test_sync_by_txid_is_idempotent_and_filters_kept(app):
    """Repeated sync is idempotent by txnId; filters by lot/date/type still work.
    Source: task R1.3; openapi /transactions parameters.
    """
    D = "2027-04-05"
    r1 = sync_transactions(app, lotCode="L03", businessDate=D)
    expect(r1, 200, "首次同步 L03 2027-04-05")
    first_count = txns_by_date(app, D, lot_code="L03")["total"]
    assert first_count >= 13, "首次同步后应有 13 条，实际 %s" % first_count
    r2 = sync_transactions(app, lotCode="L03", businessDate=D)
    expect(r2, 200, "重复同步 L03 2027-04-05")
    second = r2.json()
    assert second.get("inserted", 0) == 0, "重复同步不应新增记录: inserted=%r" % second.get("inserted")
    assert txns_by_date(app, D, lot_code="L03")["total"] == first_count, "重复同步不应改变总数"

    # Filters: lotCode, businessDate, txnType, dateFrom/dateTo
    all_rows = list_transactions(app, limit=1000)
    assert all_rows["total"] == 1200, "种子流水总数期望 1200，实际 %s" % all_rows["total"]
    for t in all_rows["items"]:
        assert isinstance(t["amountFen"], int), "amountFen 必须为整数，实际 %r" % t["amountFen"]
        assert isinstance(t["signedAmountFen"], int), "signedAmountFen 必须为整数，实际 %r" % t["signedAmountFen"]
        if t["txnType"] == "REFUND":
            assert t["signedAmountFen"] == -t["amountFen"], "退款带符号金额应为负数: %r" % t
        else:
            assert t["signedAmountFen"] == t["amountFen"], "PAY 带符号金额应为正数: %r" % t
    refunds = list_transactions(app, txnType="REFUND", limit=5)
    assert refunds["total"] > 0 and all(t["txnType"] == "REFUND" and t["signedAmountFen"] < 0 for t in refunds["items"]), (
        "txnType=REFUND 过滤应只返回负向退款")
    pays = list_transactions(app, txnType="PAY", limit=5)
    assert all(t["txnType"] == "PAY" for t in pays["items"]), "txnType=PAY 过滤应只返回 PAY"
    d1 = list_transactions(app, businessDate="2027-04-01", limit=1000)
    assert d1["total"] == 40, "2027-04-01 应有 40 条，实际 %s" % d1["total"]
    lot_only = list_transactions(app, lotCode="L01", limit=1000)
    assert lot_only["total"] == 420, "L01 应有 420 条，实际 %s" % lot_only["total"]
    ranged = list_transactions(app, dateFrom="2027-04-01", dateTo="2027-04-03", limit=1000)
    assert ranged["total"] == 120, "04-01..04-03 应有 120 条，实际 %s" % ranged["total"]


def test_business_date_is_utc_plus_8_and_float_rejected(app):
    """Business date uses occurredAt in UTC+08:00; float yuan/fen values rejected.
    Source: task R1.2, R1.3; openapi amountFen integer; csv-format integer only.
    """
    c = app.client
    D_UTC = "2027-04-13"
    # A transaction at 2027-04-12T16:30:00Z is 2027-04-13 00:30 +08:00.
    edge = {"txnId": "EDGE-UTC-0001", "lotCode": "L01", "txnType": "PAY",
            "amountFen": 880, "feeFen": 5, "occurredAt": "2027-04-12T16:30:00Z",
            "status": "SETTLED", "memo": "utc edge"}
    app.gateway.add_transaction(edge)
    r = sync_transactions(app, lotCode="L01", businessDate=D_UTC)
    expect(r, 200, "同步携带 UTC 时间戳的流水")
    found = None
    for t in list_transactions(app, lotCode="L01", limit=1000)["items"]:
        if t["txnId"] == "EDGE-UTC-0001":
            found = t
            break
    assert found is not None, "UTC 边缘交易应被拉入"
    assert found["businessDate"] == "2027-04-13", (
        "16:30Z 应归入 UTC+08:00 的 2027-04-13，实际 businessDate=%r" % found["businessDate"])
    assert found["signedAmountFen"] == 880 and isinstance(found["amountFen"], int), "金额应为整数 880"

    # Float values must be rejected on manual ledger and sync webhook boundaries.
    for bad in (12.5, 100.5, "12.5", "100.5"):
        r = c.post("/api/ledger/manual", headers=app.headers("cashier"),
                   json={"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash",
                         "amountFen": bad, "note": "float-check"})
        assert r.status_code == 422, "手工台账 amountFen=%r 期望 422，实际 %s（%s）" % (bad, r.status_code, r.text[:200])

    # Strict integer-fen validation (task R1.2 / openapi amountFen integer; signing.md 金额与手续费口径):
    # numeric strings, fractional strings and booleans are rejected at the API boundary as well.
    for bad in ("100", "100.5", True):
        r = c.post("/api/ledger/manual", headers=app.headers("cashier"),
                   json={"lotCode": "L03", "businessDate": "2027-04-30", "kind": "cash",
                         "amountFen": bad, "note": "strict-integer-check"})
        assert r.status_code == 422, "手工台账 amountFen=%r 期望 422（仅接受 JSON 整数分），实际 %s（%s）" % (
            bad, r.status_code, r.text[:200])


def test_webhook_rejects_non_integer_amount(app):
    """Webhook: 金额一律整数分，禁止浮点元 -- non-integer amountFen/feeFen in the event JSON must be rejected (400/422), never truncated or rounded into stored fen.
    Source: task R1.2; contracts/openapi.yaml webhook data schema amountFen/feeFen {type: integer};
    contracts/signing.md (verify signature then JSON-validate the event).
    KNOWN FINDING: the reference implementation accepts numeric floats such as 100.5 and silently truncates them to 100.
    """
    from support import post_webhook
    # Baseline: an all-integer event is accepted.
    ok = {"eventId": "EV-INT-1", "eventType": "transaction.settled",
          "occurredAt": "2027-04-29T10:00:00+08:00",
          "data": {"txnId": "INT-WB-1", "lotCode": "L03", "txnType": "PAY",
                   "amountFen": 100, "feeFen": 4, "occurredAt": "2027-04-29T10:00:00+08:00",
                   "status": "SETTLED", "memo": "integer baseline"}}
    r = post_webhook(app, body=ok)
    expect(r, 200, "整数分回调应被接受")

    # A numeric float amount must be rejected, not silently truncated to 100.
    ev = {"eventId": "EV-FLOAT-1", "eventType": "transaction.settled",
          "occurredAt": "2027-04-30T10:00:00+08:00",
          "data": {"txnId": "FLOAT-WB-1", "lotCode": "L03", "txnType": "PAY",
                   "amountFen": 100.5, "feeFen": 4, "occurredAt": "2027-04-30T10:00:00+08:00",
                   "status": "SETTLED", "memo": "float"}}
    r = post_webhook(app, body=ev)
    if r.status_code not in (400, 422):
        stored = None
        for t in list_transactions(app, lotCode="L03", businessDate="2027-04-30", limit=1000)["items"]:
            if t["txnId"] == "FLOAT-WB-1":
                stored = t
                break
        raise AssertionError(
            "回调 amountFen 为浮点数 100.5 期望 400/422（金额一律整数分，禁止浮点），实际 HTTP %s；"
            "落库记录=%r；响应=%s" % (r.status_code, stored, r.text[:300]))
