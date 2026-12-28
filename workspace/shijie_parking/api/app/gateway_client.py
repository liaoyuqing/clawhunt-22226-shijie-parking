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
    return response.json()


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
