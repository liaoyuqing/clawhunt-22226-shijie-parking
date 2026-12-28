from __future__ import annotations

import httpx

from . import config


class GatewayError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _headers() -> dict[str, str]:
    return {"X-Api-Key": config.gateway_api_key()}


def fetch_transactions_page(lot_code: str, business_date: str, cursor: str | None = None) -> dict:
    params = {"lotCode": lot_code, "businessDate": business_date}
    if cursor:
        params["cursor"] = cursor
    try:
        response = httpx.get(
            config.gateway_base_url() + "/v2/transactions",
            params=params,
            headers=_headers(),
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise GatewayError("gateway request failed: " + exc.__class__.__name__) from exc
    if response.status_code != 200:
        raise GatewayError("gateway returned " + str(response.status_code), response.status_code)
    try:
        payload = response.json()
    except ValueError as exc:
        raise GatewayError("gateway returned non-json") from exc
    if "items" not in payload:
        raise GatewayError("gateway payload missing items")
    return payload


def fetch_all_transactions(lot_code: str, business_date: str) -> tuple[list[dict], int]:
    """Follow nextCursor until exhausted; dedupe txnId and tolerate repeated cursors."""
    items: list[dict] = []
    seen_ids: set[str] = set()
    seen_cursors: set[str] = set()
    cursor: str | None = None
    pages = 0
    same_cursor_retries = 0
    while True:
        payload = fetch_transactions_page(lot_code, business_date, cursor)
        pages += 1
        for item in payload.get("items", []):
            txn_id = item.get("txnId")
            if not txn_id or txn_id in seen_ids:
                continue
            seen_ids.add(txn_id)
            items.append(item)
        next_cursor = payload.get("nextCursor")
        if not next_cursor:
            break
        if next_cursor == cursor:
            same_cursor_retries += 1
            if same_cursor_retries > 3:
                break
            continue
        same_cursor_retries = 0
        if next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
        if pages > 5000:
            raise GatewayError("gateway cursor did not converge")
    return items, pages


def fetch_statement_bytes(business_date: str) -> bytes:
    try:
        response = httpx.get(
            config.gateway_base_url() + "/v2/settlement-files/" + business_date,
            headers=_headers(),
            timeout=20,
        )
    except httpx.HTTPError as exc:
        raise GatewayError("gateway request failed: " + exc.__class__.__name__) from exc
    if response.status_code != 200:
        raise GatewayError("gateway returned " + str(response.status_code), response.status_code)
    return response.content
