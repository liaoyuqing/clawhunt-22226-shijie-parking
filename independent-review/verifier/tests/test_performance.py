"""Applicable performance / efficiency checks (loose thresholds to absorb machine load).

Sources: task R1.1 (分页 nextCursor), R2.6/R2.7 (statement import recompute); round-2 feedback on pagination.
"""

from __future__ import annotations

import math
import time

from gateway_stub import business_date_of
from support import expect, get_recon, get_recon_detail, list_transactions, sync_statement, sync_transactions

# Generous budgets: this machine is shared and loaded; the check is about algorithm class
# (constant request count per page, no per-row round trips, no pathological O(n^2) blowup),
# not about tight latency.
MONTH_SYNC_BUDGET_SECONDS = 300.0
DAY_OPERATION_BUDGET_SECONDS = 30.0


def test_perf_full_month_sync_request_count_is_constant_and_bounded(app):
    """Full-month sync (1200 rows, 90 lot-days, page_size=7) pulls each page exactly once: 180 gateway requests, under a generous time budget.
    Source: task R1.1; gateway-api pagination contract.
    """
    app.gateway.set_page_size(7)
    app.gateway.reset_requests()
    t0 = time.monotonic()
    r = sync_transactions(app, dateFrom="2027-04-01", dateTo="2027-04-30")
    elapsed = time.monotonic() - t0
    expect(r, 200, "整月同步（page_size=7，1200 行 / 90 车场日）")
    body = r.json()

    counts = {}
    for t in app.gateway.transactions:
        key = (t["lotCode"], business_date_of(t["occurredAt"]))
        counts[key] = counts.get(key, 0) + 1
    expected_requests = sum(math.ceil(n / 7) for n in counts.values())
    requests = [q for q in app.gateway.requests_for("/v2/transactions")]
    assert len(counts) == 90 and sum(counts.values()) == 1200, "夹具应为 90 车场日 / 1200 行"
    assert expected_requests == 180, "page_size=7 时最少 180 次分页请求，实际期望 %d" % expected_requests
    assert len(requests) == expected_requests, (
        "整月同步应按页拉取恰好 %d 次（每页一次、不逐条请求），实际 %d 次" % (expected_requests, len(requests)))
    assert body["pulled"] == 1200, "整月同步应拉取 1200 行，实际 %r" % body.get("pulled")
    assert list_transactions(app, limit=1)["total"] == 1200, "整月同步后本地流水仍应为 1200 条（按 txnId 幂等）"

    # Re-running the same month sync must not duplicate rows and must stay bounded.
    app.gateway.reset_requests()
    t0 = time.monotonic()
    r2 = sync_transactions(app, dateFrom="2027-04-01", dateTo="2027-04-30")
    elapsed2 = time.monotonic() - t0
    expect(r2, 200, "整月同步重复执行")
    assert list_transactions(app, limit=1)["total"] == 1200, "重复整月同步不得产生重复流水"
    assert len(app.gateway.requests_for("/v2/transactions")) == expected_requests, "重复整月同步仍应恰为每页一次请求"
    assert elapsed < MONTH_SYNC_BUDGET_SECONDS and elapsed2 < MONTH_SYNC_BUDGET_SECONDS, (
        "整月同步耗时 %.1fs / %.1fs，超过宽松预算 %.0fs（疑似逐行/重复拉取或异常阻塞）" % (
            elapsed, elapsed2, MONTH_SYNC_BUDGET_SECONDS))


def test_perf_day_sync_statement_recompute_and_decisions_are_snappy(app):
    """One lot-day sync, one statement import + 3-lot recompute, list/detail reads and a decision each finish within a generous per-operation budget; request counts are minimal.
    Source: task R2.6/R2.7/R3; gateway-api.
    """
    D = "2027-04-06"
    app.gateway.reset_requests()
    t0 = time.monotonic()
    r = sync_transactions(app, lotCode="L02", businessDate=D)
    t_sync = time.monotonic() - t0
    expect(r, 200, "单日单车场同步")
    n_rows = sum(1 for t in app.gateway.transactions
                 if t["lotCode"] == "L02" and business_date_of(t["occurredAt"]) == D)
    min_requests = math.ceil(n_rows / 7)
    actual_requests = len(app.gateway.requests_for("/v2/transactions"))
    assert actual_requests == min_requests, "单车场日同步应恰好 %d 次分页请求，实际 %d 次" % (min_requests, actual_requests)
    assert r.json()["pulled"] == n_rows, "应拉齐该车场日全部 %d 行，实际 %r" % (n_rows, r.json().get("pulled"))

    app.gateway.reset_requests()
    t0 = time.monotonic()
    r = sync_statement(app, D)
    t_stmt = time.monotonic() - t0
    expect(r, 200, "日结导入并重算三车场")
    assert len(app.gateway.requests_for("/v2/settlement-files/")) == 1, "一次日结导入应只取一次日结文件"
    assert len(r.json().get("recomputed", [])) == 3, "日结导入后应重算三个车场，实际 %r" % r.json().get("recomputed")
    assert all(x["diffCount"] == 0 for x in r.json()["recomputed"]), "同步后日结与本地一致，重算应无差异"

    t0 = time.monotonic()
    listing = get_recon(app, businessDate=D)
    t_list = time.monotonic() - t0
    assert listing["total"] == 3

    t0 = time.monotonic()
    detail = get_recon_detail(app, "L02", D).json()
    t_detail = time.monotonic() - t0
    assert detail["diffCount"] == 0 and detail["localTxnCount"] == n_rows

    # Same-version re-import is an idempotent no-op and should not re-fetch or recompute.
    app.gateway.reset_requests()
    t0 = time.monotonic()
    r = sync_statement(app, D)
    t_idem = time.monotonic() - t0
    expect(r, 200, "同版本同日结重复导入")
    assert r.json().get("applied") is False, "同版本同内容再导入应 applied=false"
    assert r.json().get("recomputed") == [], "幂等重导不应重算: %r" % r.json().get("recomputed")
    assert len(app.gateway.requests_for("/v2/settlement-files/")) == 1

    # A newer statement version triggers recompute of 3 lots quickly.
    app.gateway.set_statement(D, 2)
    t0 = time.monotonic()
    r = sync_statement(app, D)
    t_recompute = time.monotonic() - t0
    expect(r, 200, "更高版本日结重算")
    assert r.json().get("statementVersion") == 2 and len(r.json().get("recomputed", [])) == 3

    for label, value in (("单日车场同步", t_sync), ("日结导入重算", t_stmt), ("对账列表", t_list),
                         ("对账明细", t_detail), ("幂等重导", t_idem), ("新版重算", t_recompute)):
        assert value < DAY_OPERATION_BUDGET_SECONDS, "%s 耗时 %.2fs 超过宽松预算 %.0fs" % (
            label, value, DAY_OPERATION_BUDGET_SECONDS)
    print("PERF single-day timings: sync=%.3fs statement=%.3fs list=%.3fs detail=%.3fs idem=%.3fs recompute=%.3fs" % (
        t_sync, t_stmt, t_list, t_detail, t_idem, t_recompute))
