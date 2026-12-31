"""Browser interaction tests (Playwright + Chromium) against the real API + built web UI.

Sources: contracts/ui.md, task R3.8/R3.9/R3.12; round-2 feedback on page filters and export.
"""

from __future__ import annotations

import csv
import io
import time

from support import (ACCOUNTS, expect, get_recon_detail, post_decision, sync_statement)


def _login(page, app, role):
    cred = ACCOUNTS[role]
    username, pw = cred[0], cred[1]
    page.goto(app.base_url + "/")
    page.get_by_label("用户名").fill(username)
    page.get_by_label("密码").fill(pw)
    page.get_by_role("button", name="登录").click()
    page.get_by_text(username).first.wait_for(timeout=20000)


def _logout(page):
    page.get_by_role("button", name="退出").click()
    page.get_by_label("用户名").wait_for(timeout=15000)


def _day_fixture(app, day):
    """Import a statement for one day: L02 has one gateway-only row -> missing_locally; local rows -> local_only."""
    rows = [{"lotCode": "L02", "txnId": "UI-GW-" + day[-2:], "txnType": "PAY",
             "occurredAt": day + "T10:00:00+08:00", "status": "SETTLED",
             "memo": "网关多出", "amountFen": 2500, "feeFen": 15}]
    app.gateway.set_statement(day, 2, rows=rows)
    expect(sync_statement(app, day), 200, "导入并重算 %s 日结" % day)
    return get_recon_detail(app, "L02", day).json()


def _open_recon_detail(page, app, day, lot="L02"):
    page.get_by_role("button", name="对账").click()
    form = page.locator("form").first
    form.locator("input").first.fill(day)
    form.get_by_role("button", name="查询").click()
    page.get_by_role("button", name="%s %s" % (lot, day)).wait_for(timeout=15000)
    page.get_by_role("button", name="%s %s" % (lot, day)).click()
    page.get_by_text("%s · %s 差异明细" % (lot, day)).wait_for(timeout=15000)


def _wait_until(predicate, timeout=20.0, interval=0.25, what="条件"):
    """Poll predicate() until it returns a truthy value; raise with the last value on timeout."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = predicate()
            if last:
                return last
        except Exception as exc:  # transient transport/parse hiccup: retry until the deadline
            last = exc
        time.sleep(interval)
    raise AssertionError("等待超时（%.1fs）：%s；最后结果=%r" % (timeout, what, last))


def _wait_recon_version(app, lot, day, expected, timeout=20.0):
    """Poll GET /api/reconciliations/{lot}/{day} until its version reaches expected (bounded)."""
    def _read():
        resp = get_recon_detail(app, lot, day)
        if resp.status_code != 200:
            return None
        body = resp.json()
        return body if body.get("version") == expected else None

    return _wait_until(_read, timeout=timeout, what="GET 明细 version 达到 %s" % expected)


def _click_decision_and_wait(page, locator, expected_status, timeout=25000):
    """Click a decision button and wait for the actual POST /decisions response (no text-proxy waits)."""
    with page.expect_response(
        lambda r: r.request.method == "POST" and "/decisions" in r.url, timeout=timeout
    ) as info:
        locator.click()
    response = info.value
    assert response.status == expected_status, (
        "决策按钮点击后 POST /decisions 期望 HTTP %s，实际 %s：%s" % (
            expected_status, response.status, response.text()[:300]))
    return response


def test_ui_login_roles_navigation_and_logout(app, browser_page):
    """Login uses accessible names 用户名/密码/登录, shows the current role, nav has 对账/流水台账/审计日志, logout returns to login.
    Source: contracts/ui.md 登录/主导航.
    """
    page = browser_page
    page.goto(app.base_url + "/")
    assert page.get_by_label("用户名").is_visible(), "登录页应有可访问名 用户名 的输入框"
    assert page.get_by_label("密码").is_visible(), "登录页应有可访问名 密码 的输入框"
    assert page.get_by_role("button", name="登录").is_visible(), "登录页应有按钮 登录"

    # Wrong password: no session, login area remains
    page.get_by_label("用户名").fill(ACCOUNTS["accountant"][0])
    page.get_by_label("密码").fill("Wrong#Password")
    page.get_by_role("button", name="登录").click()
    page.wait_for_timeout(800)
    assert page.get_by_label("用户名").is_visible(), "错误密码登录后应仍停留在登录区"

    for role in ("accountant", "admin", "auditor", "cashier"):
        if role != "accountant":
            _login(page, app, role)
        else:
            page.get_by_label("用户名").fill(ACCOUNTS[role][0])
            page.get_by_label("密码").fill(ACCOUNTS[role][1])
            page.get_by_role("button", name="登录").click()
            page.get_by_text(ACCOUNTS[role][0]).first.wait_for(timeout=20000)
        body = page.locator("body").inner_text()
        assert ACCOUNTS[role][0] in body and role in body, "登录后应显示当前用户/角色（%s）: %r" % (role, body[:200])
        for nav in ("对账", "流水台账", "审计日志"):
            assert page.get_by_role("button", name=nav).count() >= 1, "%s 登录后缺少导航按钮 %s" % (role, nav)
        _logout(page)


def test_ui_reconcile_filters_and_detail_area(app, browser_page):
    """Reconcile page: form(车场/营业日/差异类型/查询), row buttons 'L02 2027-04-01', detail shows versions/totals/diff table.
    Source: contracts/ui.md 对账页.
    """
    page = browser_page
    D = "2027-04-10"
    detail = _day_fixture(app, D)
    _login(page, app, "accountant")
    page.get_by_role("button", name="对账").click()
    form = page.locator("form").first
    selects = form.locator("select")
    assert selects.count() >= 2, "对账筛选区应含 车场 与 差异类型 两个下拉"
    lot_values = selects.nth(0).locator("option").evaluate_all("els => els.map(e => e.value)")
    assert "" in lot_values and {"L01", "L02", "L03"} <= set(lot_values), "车场下拉应有全部车场与三个车场: %r" % lot_values
    type_values = selects.nth(1).locator("option").evaluate_all("els => els.map(e => e.value)")
    assert {"", "missing_locally", "local_only", "amount_mismatch", "fee_mismatch"} <= set(type_values), (
        "差异类型下拉应有全部类型与四种差异: %r" % type_values)
    assert form.locator("input").count() >= 1, "应有 营业日 输入框"

    # Filter by 营业日 + 车场 L02
    form.locator("input").first.fill(D)
    selects.nth(0).select_option("L02")
    form.get_by_role("button", name="查询").click()
    page.get_by_role("button", name="L02 " + D).wait_for(timeout=15000)
    rows_text = page.locator("table").first.inner_text()
    assert "L01 %s" % D not in rows_text and "L03 %s" % D not in rows_text, "车场筛选应只显示 L02: %r" % rows_text[:400]

    # Filter by 差异类型 missing_locally: row shown; local_only: row hidden
    selects.nth(1).select_option("missing_locally")
    form.get_by_role("button", name="查询").click()
    page.get_by_role("button", name="L02 " + D).wait_for(timeout=15000)
    selects.nth(1).select_option("local_only")
    form.get_by_role("button", name="查询").click()
    page.wait_for_timeout(1200)
    # L02 has local rows not in the gateway statement, so local_only hits too; L01 has no missing_locally
    selects.nth(0).select_option("L01")
    selects.nth(1).select_option("missing_locally")
    form.get_by_role("button", name="查询").click()
    page.wait_for_timeout(1200)
    assert page.get_by_role("button", name="L01 " + D).count() == 0, "L01 无 missing_locally 差异，不应出现在筛选结果中"

    # Back to all, open the L02 row detail
    selects.nth(0).select_option("")
    selects.nth(1).select_option("")
    form.get_by_role("button", name="查询").click()
    page.get_by_role("button", name="L02 " + D).click()
    page.get_by_text("L02 · %s 差异明细" % D).wait_for(timeout=15000)
    body = page.locator("body").inner_text()
    assert "对账版本 %d" % detail["version"] in body, "明细区应展示当前对账版本"
    assert "日结版本 %d" % detail["statementVersion"] in body, "明细区应展示 statementVersion"
    assert "本地流水 %d 笔" % detail["localTxnCount"] in body or str(detail["localTxnCount"]) in body, "明细区应展示本地流水笔数"
    assert str(detail["localNetFen"]) in body and str(detail["gatewayNetFen"]) in body, "明细区应展示本地/网关结清额"
    for header in ("差异键", "差异类型", "本地分金额", "日结分金额", "本地手续费", "日结手续费", "人工决定"):
        assert header in body, "差异表格应含列 %s" % header
    for d in detail["diffs"]:
        assert d["diffKey"] in body, "差异表格应列出差异键 %s" % d["diffKey"]
    assert page.get_by_role("button", name="导出差异").is_visible(), "明细区应有 导出差异 按钮"


def test_ui_decision_buttons_visibility_by_role(app, browser_page):
    """确认/核销 buttons visible only to accountant/admin; cashier/auditor see 导出差异 but no decision buttons.
    Source: contracts/ui.md 对账页 last bullets.
    """
    page = browser_page
    D = "2027-04-11"
    _day_fixture(app, D)
    for role, should_see in (("accountant", True), ("admin", True), ("cashier", False), ("auditor", False)):
        _login(page, app, role)
        _open_recon_detail(page, app, D)
        confirm_buttons = page.get_by_role("button", name="确认").count()
        writeoff_buttons = page.get_by_role("button", name="核销").count()
        if should_see:
            assert confirm_buttons >= 1 and writeoff_buttons >= 1, "%s 应能看到 确认/核销 按钮，实际 %d/%d" % (
                role, confirm_buttons, writeoff_buttons)
        else:
            assert confirm_buttons == 0 and writeoff_buttons == 0, "%s 不应看到 确认/核销 按钮，实际 %d/%d" % (
                role, confirm_buttons, writeoff_buttons)
        assert page.get_by_role("button", name="导出差异").count() == 1, "%s 应能看到 导出差异" % role
        _logout(page)


def test_ui_confirm_writes_decision_and_version_conflict_refreshes(app, browser_page):
    """UI 确认 succeeds and shows 已确认; a stale UI version gets role=alert containing 版本冲突 and refreshes to latest.
    Source: contracts/ui.md 对账页 + 错误展示 (409 版本冲突).
    """
    page = browser_page
    D = "2027-04-12"
    detail = _day_fixture(app, D)
    keys = [d["diffKey"] for d in detail["diffs"]]
    assert len(keys) >= 3, "测试夹具应至少 3 条差异"
    _login(page, app, "accountant")
    _open_recon_detail(page, app, D)
    v0 = detail["version"]

    # 1) UI confirm on first diff row -> wait for the real POST /decisions response (200),
    #    then poll GET until server version is v0+1, and only then assert the row shows the decision.
    row0 = page.locator("table tr").filter(has_text=keys[0]).first
    _click_decision_and_wait(page, row0.get_by_role("button", name="确认"), 200)
    after = _wait_recon_version(app, "L02", D, v0 + 1)
    assert after["version"] == v0 + 1, "UI 确认后期望版本 %s，实际 %s" % (v0 + 1, after["version"])
    _wait_until(lambda: any(tok in row0.inner_text() for tok in ("已确认", "CONFIRMED")),
                timeout=15.0, what="明细行 %s 显示已确认状态" % keys[0])
    assert any((x.get("decision") or {}).get("decision") == "CONFIRMED" for x in after["diffs"] if x["diffKey"] == keys[0]), (
        "UI 确认应把 CONFIRMED 落到该差异上")
    assert page.get_by_role("button", name="确认").count() >= 1, "还有待处理差异，仍应有 确认 按钮"

    # 2) Another session confirms the next diff via API -> server version v0+2; UI still holds v0+1
    r = post_decision(app, "L02", D, {"diffKey": keys[1], "decision": "CONFIRMED", "comment": "other", "version": v0 + 1})
    expect(r, 200, "另一会话确认第二条差异")
    assert r.json()["version"] == v0 + 2

    # 3) Stale UI clicks 确认 on another pending row -> role=alert with 版本冲突, detail refreshes to v0+2
    pending_key = keys[2]
    row2 = page.locator("table tr").filter(has_text=pending_key).first
    _click_decision_and_wait(page, row2.get_by_role("button", name="确认"), 409)
    alert = page.locator('[role="alert"]').filter(has_text="版本冲突")
    alert.first.wait_for(timeout=15000)
    assert "版本冲突" in alert.first.inner_text(), "版本冲突 role=alert 应含 版本冲突: %r" % alert.first.inner_text()
    # The UI must refresh from the conflict response; wait for the detail header text and the server state.
    page.get_by_text("对账版本 %d" % (v0 + 2)).wait_for(timeout=15000)
    latest = _wait_recon_version(app, "L02", D, v0 + 2)
    assert latest["version"] == v0 + 2, "冲突不应推进版本，最新版本应仍为 %s，实际 %s" % (v0 + 2, latest["version"])
    assert latest["confirmedCount"] == 2, "冲突失败不应新增决定，confirmedCount 应=2，实际 %s" % latest["confirmedCount"]
    assert pending_key not in [x["diffKey"] for x in latest["diffs"] if (x.get("decision") or {}).get("decision")], (
        "冲突那次确认不应落库")
    # 4) After refresh, clicking 确认 on the still-pending row succeeds with the refreshed version
    row2_again = page.locator("table tr").filter(has_text=pending_key).first
    _click_decision_and_wait(page, row2_again.get_by_role("button", name="确认"), 200)
    latest2 = _wait_recon_version(app, "L02", D, v0 + 3)
    assert latest2["version"] == v0 + 3, "刷新后重试确认应成功并把版本推进到 %s，实际 %s" % (v0 + 3, latest2["version"])
    assert latest2["confirmedCount"] == 3
    page.get_by_text("对账版本 %d" % (v0 + 3)).wait_for(timeout=15000)


def test_ui_export_diff_csv_bom_header_and_rows(app, browser_page):
    """明细区 导出差异 downloads BOM CSV with the 9 contract columns and all current diff rows.
    Source: contracts/ui.md 导出差异; contracts/csv-format.md (BOM).
    """
    page = browser_page
    D = "2027-04-13"
    detail = _day_fixture(app, D)
    # Confirm one diff through the API first so the decision column is exercised.
    first_key = detail["diffs"][0]["diffKey"]
    expect(post_decision(app, "L02", D, {"diffKey": first_key, "decision": "CONFIRMED", "version": detail["version"]}),
           200, "确认一条差异以填充 decision 列")
    refreshed = get_recon_detail(app, "L02", D).json()
    _login(page, app, "accountant")
    _open_recon_detail(page, app, D)

    with page.expect_download(timeout=20000) as dl:
        page.get_by_role("button", name="导出差异").click()
    download = dl.value
    raw = download.path().read_bytes()
    assert raw[:3] == b"\xef\xbb\xbf", "导出 CSV 必须以 UTF-8 BOM 开头，实际前 3 字节 %r" % raw[:3]
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["diffKey", "diffType", "txnId", "txnType", "localSignedFen", "gatewaySignedFen",
                       "localFeeFen", "gatewayFeeFen", "decision"], "CSV 表头不符: %r" % rows[0]
    assert len(rows) - 1 == len(refreshed["diffs"]), "CSV 应包含当前明细的全部 %d 条差异，实际 %d 行" % (
        len(refreshed["diffs"]), len(rows) - 1)
    by_key = {r[0]: r for r in rows[1:]}
    assert set(by_key) == {d["diffKey"] for d in refreshed["diffs"]}, "CSV 差异键集合应与明细一致"
    for d in refreshed["diffs"]:
        r = by_key[d["diffKey"]]
        assert r[1] == d["diffType"], "CSV diffType 不符: %r vs %r" % (r[1], d["diffType"])
        assert r[2] == d["txnId"] and r[3] == d["txnType"], "CSV txnId/txnType 不符: %r" % r
        for idx, field in ((4, "localSignedFen"), (5, "gatewaySignedFen"), (6, "localFeeFen"), (7, "gatewayFeeFen")):
            expected = "" if d.get(field) is None else str(d[field])
            assert r[idx] == expected, "CSV %s 不符: %r vs %r" % (field, r[idx], expected)
    assert by_key[first_key][8].strip() != "", "已确认差异的 decision 列不应为空"
    pending = [d for d in refreshed["diffs"] if d["diffKey"] != first_key]
    assert pending and by_key[pending[0]["diffKey"]][8].strip() == "", "待处理差异的 decision 列应为空"


def test_ui_cashier_registers_manual_ledger_and_refund_filter(app, browser_page):
    """流水台账: manual ledger form registers a row and refreshes the list; REFUND type filter shows only REFUND with negative signed amounts.
    Source: contracts/ui.md 流水台账页.
    """
    page = browser_page
    _login(page, app, "cashier")
    page.get_by_role("button", name="流水台账").click()
    page.locator("form").nth(1).wait_for(timeout=15000)
    forms = page.locator("form")
    assert forms.count() >= 2, "流水台账页应有筛选 form 与手工台账 form"
    manual = forms.filter(has=page.get_by_role("button", name="登记")).first
    manual_status = manual.locator("button[type=submit]").first.is_enabled()
    assert manual_status, "收银应可提交手工台账"
    manual.locator("select").nth(0).select_option("L03")
    manual.locator("input").nth(0).fill("2027-04-26")
    manual.locator("select").nth(1).select_option("cash")
    manual.locator("input").nth(1).fill("1500")
    manual.locator("input").nth(2).fill("UI手工登记测试")
    manual.get_by_role("button", name="登记").click()
    page.get_by_text("UI手工登记测试").first.wait_for(timeout=15000)
    created = app.client.get("/api/ledger/manual", headers=app.headers("cashier")).json()["items"]
    new_rows = [x for x in created if x.get("note") == "UI手工登记测试"]
    assert len(new_rows) == 1 and new_rows[0]["amountFen"] == 1500 and new_rows[0]["createdBy"] == "shouyin_lin", (
        "界面登记应真实写入一条手工台账: %r" % new_rows)
    assert new_rows[0]["kind"] == "cash" and new_rows[0]["lotCode"] == "L03" and new_rows[0]["businessDate"] == "2027-04-26"
    assert len(created) == 91, "手工台账总数应为 91，实际 %s" % len(created)

    # Filter REFUND in the ledger filter form
    form0 = forms.filter(has=page.get_by_role("button", name="查询")).first
    selects = form0.locator("select")
    type_values = selects.nth(1).locator("option").evaluate_all("els => els.map(e => e.value)")
    assert {"", "PAY", "REFUND"} <= set(type_values), "流水类型下拉应有 全部/PAY/REFUND: %r" % type_values
    selects.nth(1).select_option("REFUND")
    form0.get_by_role("button", name="查询").click()
    page.get_by_text("共 150 笔").wait_for(timeout=15000)
    table = page.locator("table").filter(has_text="带符号金额分").first
    rows = table.locator("tbody tr")
    assert rows.count() == 150, "REFUND 筛选应显示 150 行，实际 %d" % rows.count()
    header_cells = table.locator("thead tr").first.inner_text().replace("\n", "\t").split("\t")
    signed_idx = header_cells.index("带符号金额分")
    for i in range(0, 150, 10):
        cells = rows.nth(i).inner_text().split("\t")
        assert cells[3] == "REFUND", "第 %d 行应为 REFUND: %r" % (i, cells)
        assert int(cells[signed_idx]) < 0, "退款行带符号金额分应为负，第 %d 行 %r" % (i, cells)
    txn_api = app.client.get("/api/transactions", headers=app.headers("cashier"), params={"txnType": "REFUND"}).json()
    assert txn_api["total"] == 150 and all(x["signedAmountFen"] < 0 for x in txn_api["items"]), "API 退款带符号金额应为负"


def test_ui_auditor_readonly_and_audit_log_page(app, browser_page):
    """Auditor cannot submit the manual form and can view the audit log table (from GET /api/audit); cashier gets a 403 无权限 notice.
    Source: contracts/ui.md 流水台账页/审计日志页/错误展示.
    """
    page = browser_page
    D = "2027-04-14"
    detail = _day_fixture(app, D)
    expect(post_decision(app, "L02", D, {"diffKey": detail["diffs"][0]["diffKey"],
                                         "decision": "WRITTEN_OFF", "comment": "UI审计检查", "version": detail["version"]}),
           200, "制造一条核销审计")
    read_audit = page.request.get(app.base_url + "/api/audit", headers=app.headers("auditor")).json()
    assert read_audit["total"] >= 2, "管理员/会计日结导入+核销后应有审计记录"

    _login(page, app, "auditor")
    page.get_by_role("button", name="流水台账").click()
    page.locator("form").nth(1).wait_for(timeout=15000)
    manual = page.locator("form").filter(has=page.get_by_role("button", name="登记")).first
    register = manual.get_by_role("button", name="登记").first
    before_total = app.client.get("/api/ledger/manual", headers=app.headers("cashier")).json()["total"]
    assert register.is_disabled(), "审计角色的 登记 按钮应为不可用（disabled）"
    # Even forcing the click must not create data.
    try:
        register.click(force=True, timeout=2000)
    except Exception:
        pass
    page.wait_for_timeout(500)
    after_total = app.client.get("/api/ledger/manual", headers=app.headers("cashier")).json()["total"]
    assert after_total == before_total == 90, "审计不得提交手工台账: %d -> %d" % (before_total, after_total)

    page.get_by_role("button", name="审计日志").click()
    page.get_by_text("共 %d 条" % read_audit["total"]).wait_for(timeout=15000)
    table = page.locator("table").first
    header_text = table.locator("thead").inner_text()
    for col in ("时间", "操作者", "动作", "车场", "营业日", "差异键", "详情"):
        assert col in header_text, "审计日志表头应含 %s: %r" % (col, header_text)
    body = table.inner_text()
    assert "decision.written_off" in body or "核销" in body, "审计日志应展示核销动作: %r" % body[:500]
    assert "kuaiji_zhou" in body, "审计日志应展示操作者"
    assert table.locator("tbody tr").count() == read_audit["total"], "审计表格行数应等于 GET /api/audit 的 total"
    _logout(page)

    _login(page, app, "cashier")
    page.get_by_role("button", name="审计日志").click()
    page.get_by_text("无权限").first.wait_for(timeout=15000)
    assert "审计日志" in page.locator("body").inner_text()
    for needle in ("decision.written_off", "statement.imported", "kuaiji_zhou"):
        assert needle not in page.locator("body").inner_text(), "收银不得看到审计数据 %s" % needle


def test_ui_401_returns_to_login_and_403_shows_no_permission(app, browser_page):
    """A 401 from a data API sends the UI back to the login area; a 403 shows 无权限.
    Source: contracts/ui.md 错误展示 (401/403).
    """
    page = browser_page
    _login(page, app, "accountant")
    # Move to another tab first so that clicking 对账 triggers a fresh /api/reconciliations request.
    page.get_by_role("button", name="流水台账").click()
    page.locator("form").first.wait_for(timeout=15000)
    page.route("**/api/reconciliations**", lambda route: route.fulfill(
        status=401, content_type="application/json", body='{"detail":"not authenticated"}'))
    page.get_by_role("button", name="对账").click()
    page.get_by_label("用户名").wait_for(timeout=15000)
    assert page.get_by_role("button", name="登录").is_visible(), "401 后应回到登录区"
    page.unroute("**/api/reconciliations**")

    _login(page, app, "cashier")
    page.route("**/api/audit**", lambda route: route.fulfill(
        status=403, content_type="application/json", body='{"detail":"forbidden"}'))
    page.get_by_role("button", name="审计日志").click()
    page.get_by_text("无权限").first.wait_for(timeout=15000)
