import os
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer

from db import SessionLocal, User

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_TTL_MINUTES = int(os.getenv("JWT_TTL_MINUTES", "30"))
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

security = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode())
    except ValueError:
        return False


def make_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=JWT_TTL_MINUTES),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


_failed_logins: dict[str, deque] = defaultdict(deque)


def register_failed_login(username: str):
    now = time.monotonic()
    bucket = _failed_logins[username]
    bucket.append(now)
    while bucket and now - bucket[0] > 60:
        bucket.popleft()


def is_rate_limited(username: str) -> bool:
    bucket = _failed_logins.get(username, deque())
    now = time.monotonic()
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    return len(bucket) >= 5


def reset_failures(username: str):
    _failed_logins.pop(username, None)


def _user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "is_admin": u.is_admin}

def require_owner(user: dict, animal: dict):
    """Чужую запись менять нельзя: 403. Админ может любую."""
    if user["is_admin"]:
        return
    if animal["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Not your record")


async def get_current_user(credentials=Depends(security)):
    if credentials is None:
        raise HTTPException(
            status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"}
        )
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])
        with SessionLocal() as session:
            user = session.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"}
        )
    if user is None:
        raise HTTPException(
            status_code=401, detail="Invalid token", headers={"WWW-Authenticate": "Bearer"}
        )
    return _user_out(user)
