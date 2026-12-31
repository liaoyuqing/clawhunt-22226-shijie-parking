from __future__ import annotations

import argparse
import json
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from signing import sign, signed_headers  # noqa: E402


def _post(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, str]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8")


def event(event_id: str, event_type: str, lot: str, date: str, txn_id: str, txn_type: str, amount: int, minute: int, status: str):
    hour = 0 if minute < 60 else 9
    occurred = date + "T" + str(hour).zfill(2) + ":" + str(minute % 60).zfill(2) + ":00+08:00"
    return {
        "eventId": event_id,
        "eventType": event_type,
        "occurredAt": occurred,
        "data": {
            "txnId": txn_id,
            "lotCode": lot,
            "txnType": txn_type,
            "amountFen": amount,
            "feeFen": -((amount * 6) // 1000) if txn_type == "REFUND" else (amount * 6) // 1000,
            "occurredAt": occurred,
            "status": status,
            "memo": "情景演练事件",
        },
    }


def send_event(base_url: str, secret: str, payload: dict, timestamp: int | None = None) -> tuple[int, str]:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json", **signed_headers(secret, raw, timestamp)}
    return _post(base_url.rstrip("/") + "/webhooks/settlement", raw, headers)


def scenario_webhooks(args) -> None:
    base = args.base_url.rstrip("/")
    lot = args.lot
    date = args.date
    txn = "SIM" + date.replace("-", "") + "0001"
    if args.scenario == "expired":
        payload = event("evt-expired-" + txn, "transaction.settled", lot, date, txn, "PAY", 1500, 120, "SETTLED")
        status, body = send_event(base, args.secret, payload, int(datetime.now(timezone.utc).timestamp()) - 3600)
        print(json.dumps({"scenario": args.scenario, "status": status, "body": body}, ensure_ascii=False))
        return
    if args.scenario == "out_of_order":
        settled = event("evt-ooo-settled-" + txn, "transaction.settled", lot, date, txn, "PAY", 1500, 120, "SETTLED")
        authorized = event("evt-ooo-auth-" + txn, "transaction.authorized", lot, date, txn, "PAY", 1500, 120, "AUTH")
        first = send_event(base, args.secret, settled)
        second = send_event(base, args.secret, authorized)
        print(json.dumps({"scenario": args.scenario, "settled": first[0], "late_auth": second[0], "body": second[1]}, ensure_ascii=False))
        return
    if args.scenario == "replay":
        payload = event("evt-replay-" + txn, "transaction.settled", lot, date, txn, "PAY", 2100, 240, "SETTLED")
        first = send_event(base, args.secret, payload)
        second = send_event(base, args.secret, payload)
        print(json.dumps({"scenario": args.scenario, "first": first[0], "second": second[0], "same_body": first[1] == second[1]}, ensure_ascii=False))
        return
    if args.scenario == "refund":
        refund = event("evt-refund-" + txn, "transaction.refunded", lot, date, txn + "R", "REFUND", 700, 300, "SETTLED")
        print(json.dumps({"scenario": args.scenario, "status": send_event(base, args.secret, refund)[0]}, ensure_ascii=False))
        return
    raise SystemExit("unknown scenario")


def scenario_race(args) -> None:
    base = args.base_url.rstrip("/")
    url = base + "/api/reconciliations/" + args.lot + "/" + args.date + "/decisions"
    body = json.dumps(
        {"diffKey": args.diff_key, "decision": "CONFIRMED", "comment": "并发演练", "version": args.version}
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + args.token}
    results: list[tuple[int, str]] = []
    lock = threading.Lock()

    def worker() -> None:
        result = _post(url, body, headers)
        with lock:
            results.append(result)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(json.dumps({"statuses": sorted(item[0] for item in results)}, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Xiqiao simulator scenario runner")
    sub = parser.add_subparsers(dest="command", required=True)
    webhooks = sub.add_parser("webhook")
    webhooks.add_argument("--base-url", required=True)
    webhooks.add_argument("--secret", default="xiqiao-local-webhook-secret")
    webhooks.add_argument("--scenario", choices=["expired", "out_of_order", "replay", "refund"], required=True)
    webhooks.add_argument("--lot", default="L01")
    webhooks.add_argument("--date", default="2027-04-05")
    race = sub.add_parser("race")
    race.add_argument("--base-url", required=True)
    race.add_argument("--token", required=True)
    race.add_argument("--lot", default="L01")
    race.add_argument("--date", default="2027-04-05")
    race.add_argument("--diff-key", required=True)
    race.add_argument("--version", type=int, required=True)
    args = parser.parse_args()
    if args.command == "webhook":
        scenario_webhooks(args)
    else:
        scenario_race(args)


if __name__ == "__main__":
    main()