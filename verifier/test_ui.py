from __future__ import annotations

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from conftest import ACCOUNTS, auth, get_detail, import_statement

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(os.environ.get("SHIJIE_SKIP_UI") == "1", reason="UI tests disabled"),
]

SCREENSHOT_DIR = os.environ.get("SHIJIE_SCREENSHOT_DIR")


def shot(page, name: str) -> None:
    if not SCREENSHOT_DIR:
        return
    try:
        target = Path(SCREENSHOT_DIR)
        target.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(target / name), full_page=True)
    except Exception:
        pass


def login(page, base_url: str, role: str) -> None:
    page.set_default_timeout(20000)
    page.goto(base_url + "/")
    page.get_by_label("用户名").fill(ACCOUNTS[role][0])
    page.get_by_label("密码").fill(ACCOUNTS[role][1])
    page.get_by_role("button", name="登录", exact=True).click()
    expect(page.get_by_test_id("role-badge")).to_contain_text(role)
    page.locator("option[value='L01']").first.wait_for(state="attached", timeout=20000)


def add_gateway_only(api, day: str, lot: str, suffix: str, amount: int) -> str:
    txn_id = "XQVERIFY-UI-" + suffix
    api.gateway_state.add(
        {
            "txnId": txn_id,
            "lotCode": lot,
            "txnType": "PAY",
            "amountFen": amount,
            "feeFen": 10,
            "occurredAt": day + "T09:30:00+08:00",
            "status": "SETTLED",
            "memo": "界面演练",
        }
    )
    return txn_id


def publish_statement(api, tokens, day: str) -> None:
    with api.client() as client:
        code, body = import_statement(client, tokens["accountant"], day)
        assert code == 200, body


@pytest.mark.ui
def test_cashier_readonly_filters_and_legacy_ledger(api, tokens, browser):
    day = "2027-04-13"
    txn_l01 = add_gateway_only(api, day, "L01", "C1", 1800)
    add_gateway_only(api, day, "L02", "C2", 2200)
    publish_statement(api, tokens, day)

    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = context.new_page()
    login(page, api.base_url, "cashier")
    page.get_by_role("button", name="对账", exact=True).click()
    form = page.get_by_role("form", name="对账筛选")
    form.get_by_label("车场").select_option("L01")
    form.get_by_label("营业日").fill(day)
    form.get_by_label("差异类型").select_option("missing_locally")
    form.get_by_role("button", name="查询", exact=True).click()
    row_button = page.get_by_role("button", name="L01 " + day, exact=True)
    expect(row_button).to_be_visible()
    expect(page.get_by_role("button", name="L02 " + day, exact=True)).to_have_count(0)
    row_button.click()
    detail = page.locator("div[aria-label='对账明细']")
    expect(detail).to_be_visible()
    diff_row = detail.locator("tr", has_text=txn_l01)
    expect(diff_row).to_be_visible()
    expect(diff_row).to_contain_text("日结有本地无")
    expect(diff_row.get_by_role("button", name="确认", exact=True)).to_have_count(0)
    expect(detail.get_by_role("button", name="导出差异", exact=True)).to_be_visible()
    shot(page, "ui-cashier-readonly-detail.png")

    page.get_by_role("button", name="流水台账", exact=True).click()
    ledger = page.locator("section[aria-label='流水台账']")
    filter_form = page.get_by_role("form", name="流水筛选")
    filter_form.get_by_label("类型").select_option("REFUND")
    filter_form.get_by_role("button", name="查询", exact=True).click()
    rows = ledger.locator("table").first.locator("tbody tr")
    expect(rows.first).to_be_visible()
    assert rows.count() > 0
    for index in range(rows.count()):
        assert rows.nth(index).locator("td").nth(3).inner_text() == "REFUND"

    manual_form = page.get_by_role("form", name="手工台账")
    manual_form.get_by_label("营业日").fill("2027-04-30")
    manual_form.get_by_label("金额（分）").fill("2345")
    manual_form.get_by_label("备注").fill("界面补录现金")
    manual_form.get_by_role("button", name="登记", exact=True).click()
    expect(ledger.locator("td", has_text="界面补录现金")).to_be_visible()
    shot(page, "ui-cashier-ledger.png")

    page.get_by_role("button", name="审计日志", exact=True).click()
    expect(page.get_by_text("无权限访问审计日志", exact=False)).to_be_visible()
    context.close()


@pytest.mark.ui
def test_accountant_confirm_conflict_and_export(api, tokens, browser):
    day = "2027-04-14"
    txn_a = add_gateway_only(api, day, "L01", "A1", 1800)
    txn_b = add_gateway_only(api, day, "L01", "A2", 2800)
    publish_statement(api, tokens, day)

    context_a = browser.new_context(accept_downloads=True)
    context_b = browser.new_context(accept_downloads=True)
    page_a = context_a.new_page()
    page_b = context_b.new_page()
    login(page_a, api.base_url, "accountant")
    login(page_b, api.base_url, "accountant")
    for page in (page_a, page_b):
        form = page.get_by_role("form", name="对账筛选")
        form.get_by_label("车场").select_option("L01")
        form.get_by_label("营业日").fill(day)
        form.get_by_role("button", name="查询", exact=True).click()
        page.get_by_role("button", name="L01 " + day, exact=True).click()
        expect(page.locator("div[aria-label='对账明细']")).to_be_visible()

    detail_a = page_a.locator("div[aria-label='对账明细']")
    row_a = detail_a.locator("tr", has_text=txn_a)
    row_a.get_by_role("button", name="确认", exact=True).click()
    expect(row_a).to_contain_text("已确认")

    detail_b = page_b.locator("div[aria-label='对账明细']")
    row_b = detail_b.locator("tr", has_text=txn_a)
    expect(row_b.get_by_role("button", name="确认", exact=True)).to_be_enabled()
    row_b.get_by_role("button", name="确认", exact=True).click()
    expect(page_b.get_by_role("alert").filter(has_text="版本冲突")).to_be_visible()
    expect(detail_b.locator("tr", has_text=txn_a)).to_contain_text("已确认")
    shot(page_b, "ui-accountant-conflict.png")
    detail_b.locator("tr", has_text=txn_b).get_by_role("button", name="确认", exact=True).click()
    expect(detail_b.locator("tr", has_text=txn_b)).to_contain_text("已确认")
    expect(page_b.get_by_role("alert").filter(has_text="版本冲突")).to_have_count(0)
    shot(page_b, "ui-accountant-after-conflict.png")

    page_a.get_by_role("button", name="L01 " + day, exact=True).click()
    expect(detail_a.locator("tr", has_text=txn_b)).to_contain_text("已确认")
    with page_a.expect_download() as download_info:
        detail_a.get_by_role("button", name="导出差异", exact=True).click()
    download = download_info.value
    content = Path(download.path()).read_bytes()
    assert content.startswith(b"\xef\xbb\xbf")
    decoded = content.decode("utf-8-sig")
    lines = decoded.splitlines()
    assert lines[0] == "diffKey,diffType,txnId,txnType,localSignedFen,gatewaySignedFen,localFeeFen,gatewayFeeFen,decision"
    assert txn_a in decoded and txn_b in decoded
    assert ",CONFIRMED" in decoded
    assert download.suggested_filename.startswith("reconciliation-L01-")
    assert download.suggested_filename.endswith(".csv")
    assert len([line for line in lines if line.strip()]) == 3
    shot(page_a, "ui-accountant-detail.png")
    context_a.close()
    context_b.close()


@pytest.mark.ui
def test_auditor_sees_audit_and_is_readonly(api, tokens, browser):
    day = "2027-04-15"
    txn_id = add_gateway_only(api, day, "L01", "U1", 2100)
    publish_statement(api, tokens, day)
    with api.client() as client:
        detail = get_detail(client, tokens["accountant"], "L01", day)
        response = client.post(
            "/api/reconciliations/L01/" + day + "/decisions",
            headers=auth(tokens["accountant"]),
            json={
                "diffKey": txn_id,
                "decision": "CONFIRMED",
                "comment": "会计确认",
                "version": detail["version"],
            },
        )
        assert response.status_code == 200, response.text

    context = browser.new_context()
    page = context.new_page()
    login(page, api.base_url, "auditor")
    form = page.get_by_role("form", name="对账筛选")
    form.get_by_label("车场").select_option("L01")
    form.get_by_label("营业日").fill(day)
    form.get_by_role("button", name="查询", exact=True).click()
    page.get_by_role("button", name="L01 " + day, exact=True).click()
    detail_el = page.locator("div[aria-label='对账明细']")
    diff_row = detail_el.locator("tr", has_text=txn_id)
    expect(diff_row).to_contain_text("已确认")
    expect(diff_row.get_by_role("button", name="确认", exact=True)).to_have_count(0)
    page.get_by_role("button", name="审计日志", exact=True).click()
    audit_section = page.locator("section[aria-label='审计日志']")
    expect(audit_section).to_contain_text("decision.confirmed")
    expect(audit_section).to_contain_text("会计确认")
    shot(page, "ui-auditor-audit.png")
    context.close()
