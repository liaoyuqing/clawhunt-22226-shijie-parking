from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuthSession, User


def current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "需要登录"})
    token = authorization.split(" ", 1)[1].strip()
    session = db.get(AuthSession, token)
    if session is None:
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "登录已失效"})
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail={"code": "unauthorized", "message": "账号不存在"})
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "forbidden",
                    "message": "当前角色无权执行该操作",
                    "role": user.role,
                    "allowed": list(roles),
                },
            )
        return user

    return dependency
