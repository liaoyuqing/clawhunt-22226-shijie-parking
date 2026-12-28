from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import AuthSession, User
from ..schemas import LoginIn
from ..security import new_token, verify_password
from ..timeutil import now_iso

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_dict(user: User) -> dict:
    return {"username": user.username, "displayName": user.display_name, "role": user.role}


@router.post("/login")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.username, payload.password, user.password_hash):
        raise HTTPException(
            status_code=401, detail={"code": "invalid_credentials", "message": "用户名或密码错误"}
        )
    token = new_token()
    db.add(AuthSession(token=token, user_id=user.id, created_at=now_iso()))
    db.commit()
    return {"token": token, "user": _user_dict(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return _user_dict(user)


@router.post("/logout")
def logout(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.commit()
    return {"ok": True}
