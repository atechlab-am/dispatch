from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.models import User, UserRole, RefreshToken
from ..schemas import LoginIn, TokenOut, LoginResultOut, Verify2FAIn, LogoutIn, RefreshIn, UserOut
from ..security import (
    verify_password, hash_password, create_access_token, create_refresh_token,
    hash_token, get_current_user,
    create_2fa_pending_token, verify_2fa_pending_token,
)
from .. import config
from ..notifications import create_notification
from ..ratelimit import client_ip, limiter
from .. import totp as totp_lib

router = APIRouter(prefix="/auth", tags=["auth"])
_limiter = limiter  # shared instance (kept under this name; tests reset it)


def _issue_tokens(db: Session, user: User) -> TokenOut:
    access = create_access_token(user.id)
    raw_refresh, expires_at = create_refresh_token(user.id)
    db.add(RefreshToken(
        token_hash=hash_token(raw_refresh),
        user_id=user.id,
        expires_at=expires_at,
    ))
    db.commit()
    return TokenOut(access_token=access, refresh_token=raw_refresh)


MAX_2FA_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


def _notify_admins_of_lockout(db: Session, user: User, what: str, minutes: int, ip: str | None = None) -> None:
    """Tell every active admin that an account just locked. Locking is also how someone can deny a victim
    access by guessing wrongly on purpose, so staff should see it. Fires once per lock (the counter resets
    when it trips and the account refuses attempts while locked). Added to the caller's transaction."""
    where = f" from {ip}" if ip else ""
    message = f"{user.name} ({user.email}) was locked out of {what} for {minutes} minutes after repeated failed attempts{where}"
    for (uid,) in db.query(User.id).filter(User.role == UserRole.admin, User.active == True).all():  # noqa: E712
        create_notification(db, user_id=uid, ticket_id=None, kind="account_locked", message=message[:500])


def _check_second_factor(db: Session, user: User, code: str, ip: str | None = None) -> bool:
    """Validate a TOTP code or backup code for `user`. Returns True on success.

    - A TOTP code is single-use: its time step is claimed with a conditional UPDATE, so a replayed
      code (or two concurrent requests presenting the same one) fails.
    - A backup code is consumed with a compare-and-swap on the stored hash list, so it can't be
      spent twice by racing requests.
    - After MAX_2FA_ATTEMPTS wrong codes the 2FA step is locked for LOCKOUT_MINUTES (HTTP 429) for
      that account, whatever token or IP the guesses come from — without this the 5-minute pending
      login token allowed brute-forcing the 6-digit code.
    """
    now = datetime.now(timezone.utc)
    locked_until = user.totp_locked_until
    if locked_until is not None:
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                detail="Too many incorrect codes. Try again in a few minutes.")

    users = db.query(User).filter(User.id == user.id)
    ok = False
    secret = totp_lib.decrypt_secret(user.totp_secret)
    step = totp_lib.verify_code_step(secret, code, user.totp_last_step)
    if step is not None:
        claimed = users.filter(or_(User.totp_last_step.is_(None), User.totp_last_step < step)).update(
            {User.totp_last_step: step}, synchronize_session=False)
        ok = bool(claimed)
        if ok and totp_lib.needs_reencrypt(user.totp_secret):
            users.update({User.totp_secret: totp_lib.encrypt_secret(secret)}, synchronize_session=False)
    else:
        remaining = totp_lib.consume_backup_code(user.backup_codes, code)
        if remaining is not None:
            ok = bool(users.filter(User.backup_codes == user.backup_codes).update(
                {User.backup_codes: remaining}, synchronize_session=False))

    if ok:
        users.update({User.totp_failed_attempts: 0, User.totp_locked_until: None}, synchronize_session=False)
        db.commit()
        db.refresh(user)
        return True

    users.update({User.totp_failed_attempts: User.totp_failed_attempts + 1}, synchronize_session=False)
    db.flush()
    db.refresh(user)
    if user.totp_failed_attempts >= MAX_2FA_ATTEMPTS:
        users.update({User.totp_failed_attempts: 0,
                      User.totp_locked_until: now + timedelta(minutes=LOCKOUT_MINUTES)}, synchronize_session=False)
        _notify_admins_of_lockout(db, user, "two-factor verification", LOCKOUT_MINUTES, ip)
    db.commit()
    return False


MAX_LOGIN_ATTEMPTS = 10
LOGIN_LOCKOUT_MINUTES = 15
_DUMMY_HASH = hash_password("dummy-password-for-timing")


@router.post("/login", response_model=LoginResultOut)
@_limiter.limit("10/minute")
def login(request: Request, body: LoginIn, db: Session = Depends(get_db)):
    """Per-IP rate limiting alone does not stop a slow guess spread over many addresses, so an
    account also locks for LOGIN_LOCKOUT_MINUTES after MAX_LOGIN_ATTEMPTS wrong passwords in a row.
    While locked the password is not accepted, so guesses during the lock gain nothing.

    A locked account answers exactly like an unknown email or a wrong password (401, same message, a
    bcrypt check still runs) so the response never reveals whether an account exists or is locked."""
    now = datetime.now(timezone.utc)
    # Any case; an exact match wins if two old accounts differ only in case.
    user = (db.query(User).filter(func.lower(User.email) == body.email.lower(), User.active == True)
            .order_by((User.email == body.email).desc(), User.id).first())
    locked = False
    if user and user.login_locked_until is not None:
        until = user.login_locked_until
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        locked = until > now
    if locked or not user:
        verify_password(body.password, _DUMMY_HASH)   # keep timing close to a real wrong-password check
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    if not verify_password(body.password, user.password_hash):
        accounts = db.query(User).filter(User.id == user.id)
        accounts.update({User.login_failed_attempts: User.login_failed_attempts + 1}, synchronize_session=False)
        db.flush()
        db.refresh(user)
        if user.login_failed_attempts >= MAX_LOGIN_ATTEMPTS:
            accounts.update({User.login_failed_attempts: 0,
                             User.login_locked_until: now + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)},
                            synchronize_session=False)
            _notify_admins_of_lockout(db, user, "sign-in", LOGIN_LOCKOUT_MINUTES, client_ip(request))
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    if user.login_failed_attempts or user.login_locked_until:
        user.login_failed_attempts = 0
        user.login_locked_until = None
        db.commit()

    if config.FEATURE_2FA and user.totp_enabled:
        return LoginResultOut(requires_2fa=True, login_token=create_2fa_pending_token(user.id))

    tokens = _issue_tokens(db, user)
    return LoginResultOut(access_token=tokens.access_token, refresh_token=tokens.refresh_token)


@router.post("/login/2fa", response_model=TokenOut)
@_limiter.limit("10/minute")
def login_2fa(request: Request, body: Verify2FAIn, db: Session = Depends(get_db)):
    user_id = verify_2fa_pending_token(body.login_token)
    user = db.query(User).filter(User.id == user_id, User.active == True).first()
    if not user or not user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired login session")

    if _check_second_factor(db, user, body.code, client_ip(request)):
        return _issue_tokens(db, user)

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication code")


@router.post("/refresh", response_model=TokenOut)
@_limiter.limit("30/minute")
def refresh(request: Request, body: RefreshIn, db: Session = Depends(get_db)):
    token_hash = hash_token(body.refresh_token)
    now = datetime.now(timezone.utc)

    record = db.query(RefreshToken).filter(
        RefreshToken.token_hash == token_hash,
        RefreshToken.expires_at > now,
    ).first()

    if not record:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

    user = db.query(User).filter(User.id == record.user_id, User.active == True).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    # Rotate — delete old, issue new. The DELETE is the atomic claim on the token: if a concurrent
    # request already rotated it, zero rows match and this request is refused (instead of both
    # requests minting a fresh refresh token from the same old one).
    claimed = db.query(RefreshToken).filter(RefreshToken.id == record.id).delete()
    if not claimed:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")
    access = create_access_token(user.id)
    raw_refresh, expires_at = create_refresh_token(user.id)
    db.add(RefreshToken(
        token_hash=hash_token(raw_refresh),
        user_id=user.id,
        expires_at=expires_at,
    ))
    db.commit()

    return TokenOut(access_token=access, refresh_token=raw_refresh)


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    out = UserOut.model_validate(current_user)
    if current_user.totp_enabled:
        out.backup_codes_remaining = totp_lib.backup_codes_remaining(current_user.backup_codes)
    return out


@router.post("/logout")
def logout(
    body: Optional[LogoutIn] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tokens = db.query(RefreshToken).filter(RefreshToken.user_id == current_user.id)
    if body and body.refresh_token:   # this device only
        tokens = tokens.filter(RefreshToken.token_hash == hash_token(body.refresh_token))
    tokens.delete()
    db.commit()
    return {"ok": True}


# ─── Two-factor auth setup (self-service, on the current user's own account) ──

def _require_2fa_enabled():
    if not config.FEATURE_2FA:
        raise HTTPException(status_code=503, detail="This feature is disabled")


class TwoFASetupOut(BaseModel):
    secret: str
    qr_code: str  # data: URI SVG


@router.post("/2fa/setup", response_model=TwoFASetupOut)
def setup_2fa(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generates a new secret and QR code. Not yet active — /2fa/enable must
    verify a code from it first. Calling this again before enabling replaces
    the pending secret (e.g. the user rescans after a first failed attempt)."""
    _require_2fa_enabled()
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor auth is already enabled")
    secret = totp_lib.generate_secret()
    current_user.totp_secret = totp_lib.encrypt_secret(secret)
    db.commit()
    uri = totp_lib.provisioning_uri(secret, current_user.email)
    return TwoFASetupOut(secret=secret, qr_code=totp_lib.qr_code_data_uri(uri))


class TwoFAEnableIn(BaseModel):
    code: str = Field(..., max_length=20)


class TwoFAEnableOut(BaseModel):
    backup_codes: list[str]


@router.post("/2fa/enable", response_model=TwoFAEnableOut)
@_limiter.limit("10/minute")
def enable_2fa(
    request: Request,
    body: TwoFAEnableIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_2fa_enabled()
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor auth is already enabled")
    if not current_user.totp_secret:
        raise HTTPException(status_code=400, detail="Call /auth/2fa/setup first")
    step = totp_lib.verify_code_step(totp_lib.decrypt_secret(current_user.totp_secret), body.code)
    if step is None:
        raise HTTPException(status_code=400, detail="Invalid authentication code")

    codes, hashed_json = totp_lib.generate_backup_codes()
    current_user.totp_enabled = True
    current_user.totp_last_step = step  # the code used to enable can't also be used to log in
    current_user.totp_failed_attempts = 0
    current_user.totp_locked_until = None
    current_user.backup_codes = hashed_json
    db.commit()
    return TwoFAEnableOut(backup_codes=codes)


class TwoFADisableIn(BaseModel):
    password: str
    # A current authenticator code or an unused backup code. The password alone isn't enough: with
    # only a password, whoever holds a stolen session (or the password) could switch 2FA off.
    code: str = Field(..., max_length=20)


@router.post("/2fa/disable", status_code=status.HTTP_204_NO_CONTENT)
@_limiter.limit("5/minute")
def disable_2fa(
    request: Request,
    body: TwoFADisableIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_2fa_enabled()
    if not verify_password(body.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect password")
    if current_user.totp_enabled and not _check_second_factor(db, current_user, body.code):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication code")
    current_user.totp_enabled = False
    current_user.totp_secret = None
    current_user.backup_codes = None
    current_user.totp_last_step = None
    current_user.totp_failed_attempts = 0
    current_user.totp_locked_until = None
    db.commit()
