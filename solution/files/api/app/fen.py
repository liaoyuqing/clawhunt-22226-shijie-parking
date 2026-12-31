from __future__ import annotations


def strict_int_fen(value, field: str = "amountFen") -> int:
    """Integer fen only: JSON integers, never bool, float or numeric strings."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(field + " must be an integer number of fen")
    return value


def signed_fee_fen(value, txn_type: str) -> int:
    """Signed fee convention: PAY fee is positive, REFUND fee is negative (returned fee)."""
    amount = strict_int_fen(value, "feeFen")
    return -abs(amount) if txn_type == "REFUND" else abs(amount)
