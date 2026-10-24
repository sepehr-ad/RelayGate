from datetime import datetime, timezone

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .audit import add_audit
from .config import get_settings
from .db import get_db
from .models import AuditLog, User
from .schemas import LoginRequest, PasswordChange, TotpVerify, UserView
from .security import (
    create_session_token,
    current_user,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)


router = APIRouter(prefix="/api/auth", tags=["authentication"])
settings = get_settings()


def record_login_event(db: Session, request: Request, actor: str, action: str) -> None:
    from .security import request_ip

    db.add(
        AuditLog(
            actor=actor[:120] or "unknown",
            action=action,
            entity_type="session",
            entity_id="control-plane",
            details={},
            source_ip=request_ip(request),
        )
    )
    db.commit()


@router.post("/login", response_model=UserView)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username))
    if not user or not user.enabled or not verify_password(payload.password, user.password_hash):
        record_login_event(db, request, payload.username, "login.failed")
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if user.totp_enabled:
        if not payload.otp:
            raise HTTPException(status_code=428, detail="OTP_REQUIRED")
        secret = decrypt_secret(user.totp_secret_encrypted or "")
        if not pyotp.TOTP(secret).verify(payload.otp, valid_window=1):
            record_login_event(db, request, user.username, "login.otp_failed")
            raise HTTPException(status_code=401, detail="Invalid OTP")
    user.last_login_at = datetime.now(timezone.utc)
    record_login_event(db, request, user.username, "login.succeeded")
    response.set_cookie(
        "relaygate_session",
        create_session_token(user),
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        max_age=settings.session_minutes * 60,
        path="/",
    )
    return user


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    add_audit(db, request, user, "logout.succeeded", "session", "control-plane")
    db.commit()
    response.delete_cookie("relaygate_session", path="/")


@router.get("/me", response_model=UserView)
def me(user: User = Depends(current_user)):
    return user


@router.post("/password", status_code=204)
def change_password(
    payload: PasswordChange,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    add_audit(db, request, user, "password.changed", "user", user.id)
    db.commit()


@router.post("/totp/setup")
def setup_totp(
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    secret = pyotp.random_base32()
    user.totp_secret_encrypted = encrypt_secret(secret)
    user.totp_enabled = False
    add_audit(db, request, user, "totp.setup_started", "user", user.id)
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name=settings.app_name)
    return {"secret": secret, "provisioning_uri": uri}


@router.post("/totp/enable", status_code=204)
def enable_totp(
    payload: TotpVerify,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="Start TOTP setup first")
    secret = decrypt_secret(user.totp_secret_encrypted)
    if not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        raise HTTPException(status_code=400, detail="Invalid OTP")
    user.totp_enabled = True
    add_audit(db, request, user, "totp.enabled", "user", user.id)
    db.commit()


@router.post("/totp/disable", status_code=204)
def disable_totp(
    payload: TotpVerify,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if not user.totp_enabled or not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="TOTP is not enabled")
    secret = decrypt_secret(user.totp_secret_encrypted)
    if not pyotp.TOTP(secret).verify(payload.code, valid_window=1):
        raise HTTPException(status_code=400, detail="Invalid OTP")
    user.totp_enabled = False
    user.totp_secret_encrypted = None
    add_audit(db, request, user, "totp.disabled", "user", user.id)
    db.commit()
