from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..lock import WRITE_LOCK
from ..webhooks import WebhookError, handle_webhook

router = APIRouter(tags=["webhooks"])


@router.post("/webhooks/settlement")
async def settlement_webhook(request: Request, db: Session = Depends(get_db)):
    raw_body = await request.body()
    headers = {
        "x-timestamp": request.headers.get("x-timestamp"),
        "x-signature": request.headers.get("x-signature"),
    }
    with WRITE_LOCK:
        try:
            status_code, receipt = handle_webhook(db, raw_body, headers)
        except WebhookError as exc:
            db.rollback()
            raise HTTPException(
                status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}
            ) from exc
        db.commit()
    return JSONResponse(status_code=status_code, content=receipt)
