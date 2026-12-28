from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import require_roles
from ..models import AuditLog, User

router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("")
def list_audit(
    lotCode: str | None = None,
    businessDate: str | None = None,
    action: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_roles("accountant", "auditor", "admin")),
    db: Session = Depends(get_db),
):
    conditions = []
    if lotCode:
        conditions.append(AuditLog.lot_code == lotCode)
    if businessDate:
        conditions.append(AuditLog.business_date == businessDate)
    if action:
        conditions.append(AuditLog.action == action)
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = db.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "at": row.at,
                "actor": row.actor,
                "action": row.action,
                "lotCode": row.lot_code,
                "businessDate": row.business_date,
                "diffKey": row.diff_key,
                "detail": row.detail,
            }
            for row in rows
        ],
        "total": total,
    }
