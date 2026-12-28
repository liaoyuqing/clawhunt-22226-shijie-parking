from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import Lot, User

router = APIRouter(prefix="/api/lots", tags=["lots"])


@router.get("")
def list_lots(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Lot).order_by(Lot.code)).all()
    return {
        "items": [
            {"code": row.code, "name": row.name, "city": row.city, "spaces": row.spaces}
            for row in rows
        ]
    }
