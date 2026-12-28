"""Series-uniqueness fingerprint check for the Shijie Parking task package.

It records the anchors of this task (invented organisations, lots, data prefix,
routes, roles, event and fixture names) and scans sibling delivery packages for
the same anchors. A central series index file was not present in this work root,
so the scan covers sibling README/REVIEW/task files and the fingerprint snapshot
is stored for later series-level reconciliation.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT.parent
OWN_TOKENS = ["石阶停车", "石阶", "溪桥支付", "溪桥", "shijie", "xiqiao", "XQ2027", "XQVERIFY", "L01", "L02", "L03"]


def fingerprint() -> dict:
    openapi = (ROOT / "workspace" / "shijie_parking" / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    routes = [line.strip().rstrip(":") for line in openapi.splitlines() if line.startswith("  /")]
    csv_doc = (ROOT / "workspace" / "shijie_parking" / "contracts" / "csv-format.md").read_text(encoding="utf-8")
    return {
        "task": "石阶停车｜溪桥支付交易拉取、日结回调与人工对账（FastAPI + React，困难）",
        "organisations": ["石阶停车（虚构）", "溪桥支付（虚构）", "临川市（虚构）"],
        "lots": ["L01 石阶·钟楼停车场", "L02 石阶·河湾停车场", "L03 石阶·书院停车场"],
        "transactionIdPattern": "XQ + YYYYMMDD + 4-digit daily sequence",
        "seedConstants": ["random.Random(20270401)", "random.Random(20270402)", "2027-04-01..2027-04-30", "1200 transactions", "90 manual entries", "4 role accounts"],
        "roles": ["cashier", "accountant", "auditor", "admin"],
        "routes": routes,
        "eventTypes": ["transaction.authorized", "transaction.settled", "transaction.refunded"],
        "diffTypes": ["missing_locally", "local_only", "amount_mismatch", "fee_mismatch"],
        "decisionTypes": ["CONFIRMED", "WRITTEN_OFF"],
        "signature": "HMAC-SHA256(secret, timestamp + '.' + rawBody), 300s window",
        "csvColumns": [line.strip() for line in csv_doc.splitlines() if line.startswith("recordType,")][:1],
        "fixtureSchema": "shijie.gateway.transactions.v1",
        "cursorScheme": "urlsafe base64 of 'offset:<n>'",
        "gatewayPaths": ["/v2/transactions", "/v2/settlement-files/{businessDate}"],
    }


def sibling_files() -> list[Path]:
    found: list[Path] = []
    if not WORK.is_dir():
        return found
    for child in sorted(WORK.iterdir()):
        if not child.is_dir() or child.resolve() == ROOT.resolve():
            continue
        for name in ("README.md", "REVIEW.md", "HANDOFF.md", "task/README.md", "README-en.md"):
            candidate = child / name
            if candidate.is_file():
                found.append(candidate)
        directory = child / "task"
        if directory.is_dir():
            for candidate in sorted(directory.glob("*.md")):
                found.append(candidate)
    return found


def main() -> int:
    data = fingerprint()
    print("SERIES FINGERPRINT")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    files = sibling_files()
    collisions: list[str] = []
    scanned = 0
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        for token in OWN_TOKENS:
            if token in text:
                collisions.append(path.relative_to(WORK).as_posix() + " :: " + token)
    print("sibling files scanned: " + str(scanned))
    print("central series index file present: " + ("yes" if (WORK / "series-index.md").is_file() else "no"))
    print("domain/route anchor collisions: " + str(len(collisions)))
    for collision in collisions[:40]:
        print("  " + collision)
    print("Note: no central series index was available in this work root; this snapshot is the comparison basis for later series-level reconciliation.")
    return 1 if collisions else 0


if __name__ == "__main__":
    raise SystemExit(main())
