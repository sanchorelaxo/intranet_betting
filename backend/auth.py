from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import Depends, HTTPException, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .storage import users_store, sessions_store


SECURITY_SALT = os.environ.get("LP_SECURITY_SALT", "local-polymarket-salt")
INITIAL_BALANCE = int(os.environ.get("LP_INITIAL_BALANCE", "1000"))

auth_scheme = HTTPBearer(auto_error=False)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_pin(pin: str) -> str:
    return hashlib.sha256((SECURITY_SALT + pin).encode("utf-8")).hexdigest()


def _get_user_by_username(username: str) -> Optional[Dict]:
    data = users_store.read()
    for u in data.get("users", []):
        if u["username"].lower() == username.lower():
            return u
    return None


def _get_user_by_id(user_id: str) -> Optional[Dict]:
    data = users_store.read()
    for u in data.get("users", []):
        if u["id"] == user_id:
            return u
    return None


def create_user(username: str, pin: str) -> Dict:
    username = username.strip()
    if not username or not pin:
        raise HTTPException(status_code=400, detail="username and pin required")

    def updater(d):
        users = d.get("users", [])
        if any(u["username"].lower() == username.lower() for u in users):
            raise HTTPException(status_code=400, detail="username already exists")
        is_admin = False
        if not users:
            # First user becomes admin by default
            is_admin = True
        user = {
            "id": str(uuid.uuid4()),
            "username": username,
            "pin_hash": hash_pin(pin),
            "balance": INITIAL_BALANCE,
            "is_admin": is_admin,
            "created_at": now_iso(),
        }
        return {**d, "users": users + [user]}

    users_store.update(updater)
    user = _get_user_by_username(username)
    assert user is not None
    return user


def authenticate(username: str, pin: str) -> Dict:
    user = _get_user_by_username(username)
    if not user or user.get("pin_hash") != hash_pin(pin):
        raise HTTPException(status_code=401, detail="invalid credentials")

    token = str(uuid.uuid4())

    def updater(d):
        sessions = d.get("sessions", {})
        sessions[token] = {"user_id": user["id"], "created_at": now_iso()}
        return {**d, "sessions": sessions}

    sessions_store.update(updater)
    return {"token": token, "user": user}


def get_user_from_token(token: str) -> Optional[Dict]:
    sess = sessions_store.read().get("sessions", {}).get(token)
    if not sess:
        return None
    return _get_user_by_id(sess["user_id"]) or None


def require_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(auth_scheme)) -> Dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = credentials.credentials
    user = get_user_from_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="invalid session")
    return user


def require_admin(user: Dict = Depends(require_user)) -> Dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="admin required")
    return user
