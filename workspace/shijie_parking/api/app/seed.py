from __future__ import annotations

import json
import random
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete

from . import config
from .db import get_sessionmaker, reset_engine_cache
from .migrate import run_migrations
from .models import Lot, ManualLedger, Transaction, User
from .security import hash_password
from .timeutil import now_iso

TZ_SHANGHAI = timezone(timedelta(hours=8))
FIRST_DAY = date(2027, 4, 1)
DAYS = 30

LOTS = [
    {"code": "L01", "name": "石阶·钟楼停车场", "city": "临川", "spaces": 120},
    {"code": "L02", "name": "石阶·河湾停车场", "city": "临川", "spaces": 86},
    {"code": "L03", "name": "石阶·书院停车场", "city": "临川", "spaces": 54},
]

ACCOUNTS = [
    {"username": "shouyin_lin", "display_name": "林小满", "role": "cashier", "password": "Cashier#2027"},
    {"username": "kuaiji_zhou", "display_name": "周予安", "role": "accountant", "password": "Accountant#2027"},
    {"username": "shenji_qin", "display_name": "秦知远", "role": "auditor", "password": "Auditor#2027"},
    {"username": "guanli_chen", "display_name": "陈默", "role": "admin", "password": "Admin#2027"},
]

PAY_MEMOS = [
    "临停,首小时",
    "临停,续时",
    "夜间封顶",
    "月卡\"补差\"",
    "临停,含减免",
    "临停计费",
]


def generate_transactions() -> list[dict]:
    rng = random.Random(20270401)
    counts = [14, 13, 13]
    rows: list[dict] = []
    for day_index in range(DAYS):
        day = FIRST_DAY + timedelta(days=day_index)
        seq = 0
        pays_by_lot: dict[str, list[tuple[str, int]]] = {}
        for lot_index, lot in enumerate(LOTS):
            lot_code = lot["code"]
            for _ in range(counts[lot_index]):
                seq += 1
                txn_id = "XQ" + day.strftime("%Y%m%d") + str(seq).zfill(4)
                is_refund = seq % 8 == 0 and bool(pays_by_lot.get(lot_code))
                if is_refund:
                    original_id, original_amount = pays_by_lot[lot_code][-1]
                    amount = max(1, original_amount // 2)
                    fee = -((amount * 6) // 1000)
                    txn_type = "REFUND"
                    memo = "部分退款,原单" + original_id
                else:
                    amount = rng.randrange(300, 4801)
                    fee = (amount * 6) // 1000
                    txn_type = "PAY"
                    memo = PAY_MEMOS[rng.randrange(len(PAY_MEMOS))]
                    pays_by_lot.setdefault(lot_code, []).append((txn_id, amount))
                if seq % 5 == 0:
                    minutes = rng.randrange(0, 8 * 60)
                else:
                    minutes = rng.randrange(8 * 60, 24 * 60)
                seconds = rng.randrange(60)
                occurred = datetime(day.year, day.month, day.day, tzinfo=TZ_SHANGHAI) + timedelta(
                    minutes=minutes, seconds=seconds
                )
                rows.append(
                    {
                        "txnId": txn_id,
                        "lotCode": lot_code,
                        "txnType": txn_type,
                        "amountFen": amount,
                        "feeFen": fee,
                        "occurredAt": occurred.isoformat(timespec="seconds"),
                        "status": "SETTLED",
                        "memo": memo,
                    }
                )
    rows.sort(key=lambda row: (row["occurredAt"], row["txnId"]))
    return rows


def business_date_from_occurred(occurred_at: str) -> str:
    return datetime.fromisoformat(occurred_at).astimezone(TZ_SHANGHAI).date().isoformat()


def generate_manual_ledger() -> list[dict]:
    rng = random.Random(20270402)
    entries: list[dict] = []
    for day_index in range(DAYS):
        day = FIRST_DAY + timedelta(days=day_index)
        for lot_index, lot in enumerate(LOTS):
            kind = "cash" if (day_index + lot_index) % 2 == 0 else "monthly_card"
            if kind == "cash":
                amount = 2000 + rng.randrange(0, 60) * 100
                note = "现金箱缴存"
            else:
                amount = 30000 + rng.randrange(0, 40) * 500
                note = "月卡续费（季度）"
            entries.append(
                {
                    "lot_code": lot["code"],
                    "business_date": day.isoformat(),
                    "entry_kind": kind,
                    "amount_fen": amount,
                    "note": note,
                    "created_by": "shouyin_lin",
                    "created_at": day.isoformat() + "T20:30:00+08:00",
                }
            )
    return entries


def seed_reset() -> dict:
    data = config.data_dir()
    db_path = config.db_path()
    reset_engine_cache()
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()
    run_migrations()
    session = get_sessionmaker()()
    try:
        for lot in LOTS:
            session.add(Lot(**lot))
        for account in ACCOUNTS:
            session.add(
                User(
                    username=account["username"],
                    display_name=account["display_name"],
                    role=account["role"],
                    password_hash=hash_password(account["username"], account["password"]),
                    created_at="2027-03-15T09:00:00+08:00",
                )
            )
        for entry in generate_manual_ledger():
            session.add(ManualLedger(**entry))
        for row in generate_transactions():
            session.add(
                Transaction(
                    txn_id=row["txnId"],
                    lot_code=row["lotCode"],
                    business_date=business_date_from_occurred(row["occurredAt"]),
                    txn_type=row["txnType"],
                    amount_fen=row["amountFen"],
                    fee_fen=row["feeFen"],
                    occurred_at=row["occurredAt"],
                    status=row["status"],
                    memo=row["memo"],
                    source="seed",
                    updated_at=now_iso(),
                )
            )
        session.commit()
    finally:
        session.close()

    fixture = {
        "schema": "shijie.gateway.transactions.v1",
        "count": len(generate_transactions()),
        "transactions": generate_transactions(),
    }
    fixture_path = data / "gateway_transactions.json"
    fixture_path.write_text(
        json.dumps(fixture, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {
        "lots": len(LOTS),
        "users": len(ACCOUNTS),
        "manualLedger": len(generate_manual_ledger()),
        "transactions": len(generate_transactions()),
        "db": db_path.name,
        "gatewayFixture": fixture_path.name,
    }


if __name__ == "__main__":
    print(json.dumps(seed_reset(), ensure_ascii=False))
