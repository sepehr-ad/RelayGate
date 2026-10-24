import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User


settings = get_settings()
password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)


def _master_key_bytes() -> bytes:
    try:
        decoded = base64.urlsafe_b64decode(settings.master_key.encode("ascii"))
    except Exception as exc:
        raise RuntimeError("master_key must be URL-safe base64") from exc
    if len(decoded) != 32:
        raise RuntimeError("master_key must decode to exactly 32 bytes")
    return decoded


def encrypt_secret(plaintext: str) -> str:
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(_master_key_bytes()).encrypt(nonce, plaintext.encode("utf-8"), b"relaygate:v1")
    return base64.urlsafe_b64encode(nonce + encrypted).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    raw = base64.urlsafe_b64decode(ciphertext.encode("ascii"))
    plaintext = AESGCM(_master_key_bytes()).decrypt(raw[:12], raw[12:], b"relaygate:v1")
    return plaintext.decode("utf-8")


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def generate_client_key() -> str:
    return f"rg_{secrets.token_urlsafe(32)}"


def hash_client_key(value: str) -> str:
    return hmac.new(_master_key_bytes(), value.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_client_key(value: str, expected_hash: str) -> bool:
    return hmac.compare_digest(hash_client_key(value), expected_hash)


def create_session_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user.id),
            "username": user.username,
            "role": user.role,
            "iat": now,
            "exp": now + timedelta(minutes=settings.session_minutes),
        },
        settings.session_secret,
        algorithm="HS256",
    )


def current_user(
    session: str | None = Cookie(default=None, alias="relaygate_session"),
    db: Session = Depends(get_db),
) -> User:
    if not session:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        payload = jwt.decode(session, settings.session_secret, algorithms=["HS256"])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid session")
    user = db.scalar(select(User).where(User.id == user_id, User.enabled.is_(True)))
    if not user:
        raise HTTPException(status_code=401, detail="User is disabled or missing")
    return user


def request_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if settings.trust_proxy_headers and forwarded:
        return forwarded.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"
