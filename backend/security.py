# -*- coding: utf-8 -*-
"""认证与权限：密码哈希、JWT 签发/校验、角色守卫。

依赖：bcrypt（哈希）、PyJWT（令牌），都已在 edu_rag 环境里。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from base import Config
from backend.db import get_db
from backend.models import User

conf = Config()
bearer = HTTPBearer(auto_error=False)

ALGORITHM = "HS256"


# ---------------- 密码 ----------------
def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(raw: str, hashed: str) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(raw.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


# ---------------- 令牌 ----------------
def create_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=conf.AUTH_EXPIRE_HOURS),
    }
    return jwt.encode(payload, conf.AUTH_SECRET, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    return jwt.decode(token, conf.AUTH_SECRET, algorithms=[ALGORITHM])


# ---------------- 依赖 ----------------
def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    """从 Authorization: Bearer <token> 解析用户；未登录返回 401。"""
    if cred is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "请先登录",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_token(cred.credentials)
        user_id = int(payload["sub"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录已过期，请重新登录")
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录状态无效")

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户不存在")
    return user


def require_roles(*roles: str):
    """角色守卫工厂：require_roles("admin", "agent") 作为依赖使用。"""
    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "没有权限执行该操作")
        return user

    return _dep
