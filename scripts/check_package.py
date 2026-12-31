"""Package self-check for the Shijie Parking task package.

Verifies structure, non-empty contracts, verifier test modules, and deterministic
seeding (two fresh runs produce identical 3-lot / 1,200-transaction fixtures).
Exit code 0 means every check passed.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT / "workspace" / "shijie_parking"

REQUIRED = [
    "README.md",
    "task/README.md",
    "task/rounds/r1.md",
    "task/rounds/r2.md",
    "task/rounds/r3.md",
    "task/acceptance.md",
    "workspace/shijie_parking/README.md",
    "workspace/shijie_parking/api/app/main.py",
    "workspace/shijie_parking/api/app/seed.py",
    "workspace/shijie_parking/api/migrations/0001_init.sql",
    "workspace/shijie_parking/api/requirements.txt",
    "workspace/shijie_parking/web/package.json",
    "workspace/shijie_parking/web/package-lock.json",
    "workspace/shijie_parking/web/src/App.tsx",
    "workspace/shijie_parking/mock_gateway/server.py",
    "workspace/shijie_parking/contracts/openapi.yaml",
    "workspace/shijie_parking/contracts/signing.md",
    "workspace/shijie_parking/contracts/csv-format.md",
    "workspace/shijie_parking/contracts/gateway-api.md",
    "workspace/shijie_parking/contracts/env.md",
    "workspace/shijie_parking/contracts/ui.md",
    "workspace/shijie_parking/tests/test_legacy_ledger.py",
    "solution/README.md",
    "solution/apply.py",
    "solution/files/api/app/reconcile.py",
    "solution/files/api/app/webhooks.py",
    "solution/files/api/app/statements.py",
    "solution/files/api/app/gateway_client.py",
    "solution/files/web/src/App.tsx",
    "solution/notes/design.md",
    "verifier/README.md",
    "verifier/run_all.py",
    "verifier/conftest.py",
    "verifier/fake_gateway.py",
    "independent-review/REPORT.md",
    "independent-review/README.md",
    "independent-review/verifier/run_verifier.py",
    "independent-review/verifier/gateway_stub.py",
    "independent-review/verifier/support.py",
    "provenance/SOURCES.md",
    "provenance/LICENSES.md",
    "provenance/DEPENDENCIES.md",
    "provenance/synthetic-data.md",
    "provenance/authoring.md",
    "provenance/licenses/MIT.txt",
    "provenance/licenses/CC-BY-4.0.txt",
    "verification/ac1-package.txt",
    "verification/ac2-clean-run.txt",
    "verification/ac3-verifier-solution.txt",
    "verification/ac5-uniqueness.txt",
]

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ((" :: " + detail) if detail else ""))


def run_seed(data_dir: Path) -> tuple[dict, bytes]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(WS / "api")
    env["SHIJIE_DATA_DIR"] = str(data_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "app.seed"],
        cwd=str(WS / "api"),
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError("seed failed: " + result.stderr[-1000:])
    summary = json.loads(result.stdout.strip().splitlines()[-1])
    fixture = (data_dir / "gateway_transactions.json").read_bytes()
    return summary, fixture


def main() -> int:
    missing = [rel for rel in REQUIRED if not (ROOT / rel).is_file()]
    check("required files present", not missing, ("missing: " + ", ".join(missing)) if missing else str(len(REQUIRED)) + " files")

    task_files = [ROOT / "task" / "README.md", ROOT / "task" / "rounds" / "r1.md", ROOT / "task" / "rounds" / "r2.md", ROOT / "task" / "rounds" / "r3.md"]
    check("task statement and three feedback rounds", all(path.stat().st_size > 400 for path in task_files if path.exists()), "task/README.md + rounds/r1..r3.md")

    tests = sorted((ROOT / "verifier").glob("test_*.py"))
    functions = sum(path.read_text(encoding="utf-8").count("\ndef test_") for path in tests)
    check("verifier test modules >= 5", len(tests) >= 5, ", ".join(path.name for path in tests))
    check("verifier test functions >= 18", functions >= 18, str(functions) + " functions")

    ir_tests = sorted((ROOT / "independent-review" / "verifier" / "tests").glob("test_*.py"))
    ir_functions = sum(path.read_text(encoding="utf-8").count("\ndef test_") for path in ir_tests)
    check("independent-review test modules >= 5", len(ir_tests) >= 5, ", ".join(path.name for path in ir_tests))
    check("independent-review test functions >= 18", ir_functions >= 18, str(ir_functions) + " functions")
    ir_report = ROOT / "independent-review" / "REPORT.md"
    report_text = ir_report.read_text(encoding="utf-8") if ir_report.is_file() else ""
    check(
        "independent-review report names reviewer and scope",
        all(marker in report_text for marker in ("reviewer-22226", "solution/", "预期", "实际")),
        str(len(report_text)) + " chars",
    )

    openapi = (ROOT / "workspace" / "shijie_parking" / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    paths = [line for line in openapi.splitlines() if line.startswith("  /")]
    check("openapi path count >= 12", len(paths) >= 12, str(len(paths)) + " paths")
    contract_sizes = {}
    for name in ("openapi.yaml", "signing.md", "csv-format.md", "gateway-api.md", "env.md", "ui.md"):
        contract_sizes[name] = (WS / "contracts" / name).stat().st_size
    check("contract documents non-empty", all(size > 300 for size in contract_sizes.values()), json.dumps(contract_sizes))

    with tempfile.TemporaryDirectory(prefix="shijie-check-") as temp:
        first_dir = Path(temp) / "one"
        second_dir = Path(temp) / "two"
        first_dir.mkdir()
        second_dir.mkdir()
        summary_one, fixture_one = run_seed(first_dir)
        summary_two, fixture_two = run_seed(second_dir)
    check("seed summary lots=3 users=4 manual=90 txns=1200", summary_one == {"lots": 3, "users": 4, "manualLedger": 90, "transactions": 1200, "db": "shijie.db", "gatewayFixture": "gateway_transactions.json"}, json.dumps(summary_one, ensure_ascii=False))
    hash_one = hashlib.sha256(fixture_one).hexdigest()
    hash_two = hashlib.sha256(fixture_two).hexdigest()
    check("two seed runs produce identical gateway fixtures", hash_one == hash_two, "sha256[:16]=" + hash_one[:16])
    fixture = json.loads(fixture_one.decode("utf-8"))
    records = fixture["transactions"]
    lots = sorted({record["lotCode"] for record in records})
    days = sorted({record["occurredAt"][:10] for record in records})
    refunds = [record for record in records if record["txnType"] == "REFUND"]
    early = [record for record in records if record["occurredAt"][11:13] in ("00", "01", "02", "03", "04", "05", "06", "07")]
    check("fixture count 1200 / 3 lots / 30 days", len(records) == 1200 and len(lots) == 3 and len(days) == 30, "records=" + str(len(records)) + " lots=" + str(lots) + " days=" + str(len(days)))
    check("fixture has PAY and REFUND", len(refunds) > 0 and len(records) - len(refunds) > 0, "refunds=" + str(len(refunds)))
    check("fixture has early-morning (+08:00) timestamps", len(early) > 0, "early=" + str(len(early)))

    failed = [name for name, ok, _ in checks if not ok]
    print("-" * 60)
    print("CHECKS " + str(len(checks)) + " PASS " + str(len(checks) - len(failed)) + " FAIL " + str(len(failed)))
    if failed:
        print("FAILED: " + "; ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())