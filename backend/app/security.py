import hashlib
import time
from datetime import datetime, timedelta, timezone

import jwt
from jwt import PyJWTError as JWTError
import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .config import SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS
from .database import get_db
from .models.models import User, RefreshToken, ClientPortalUser, PortalRefreshToken
from .apikeys import KEY_PREFIX as _API_KEY_PREFIX, authenticate_api_key

bearer_scheme = HTTPBearer()


def _pw_bytes(plain: str) -> bytes:
    # bcrypt only uses the first 72 bytes. Truncating explicitly keeps every hash made by the
    # previous passlib-based code verifiable and avoids the error newer bcrypt raises past 72.
    return plain.encode("utf-8")[:72]


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(_pw_bytes(plain), bcrypt.gensalt()).decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_pw_bytes(plain), (hashed or "").encode("utf-8"))
    except ValueError:   # malformed / non-bcrypt hash: treat as a failed login, not a 500
        return False


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _now_ms() -> int:
    return int(time.time() * 1000)


def create_access_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    # "ia" = issued-at in ms. A password change records a cut-off time on the account; tokens
    # issued before it are refused even though their signature and expiry are still good.
    return jwt.encode({"sub": str(user_id), "exp": expire, "type": "access", "ia": _now_ms()},
                      SECRET_KEY, algorithm=ALGORITHM)


def revoke_access_tokens(db: Session, model, row_id: int) -> None:
    """Invalidate every access token already issued to this account (User or ClientPortalUser)."""
    db.query(model).filter(model.id == row_id).update({"sessions_revoked_ms": _now_ms()}, synchronize_session=False)


def _revoked(payload: dict, account) -> bool:
    return int(payload.get("ia", 0)) < int(account.sessions_revoked_ms or 0)


def create_2fa_pending_token(user_id: int) -> str:
    """Short-lived token issued after password verification when the user has
    2FA enabled — proves the password was already checked, but grants no API
    access (type "2fa_pending" is rejected by get_current_user). The second
    login step exchanges this plus a TOTP/backup code for real tokens."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    return jwt.encode({"sub": str(user_id), "exp": expire, "type": "2fa_pending"}, SECRET_KEY, algorithm=ALGORITHM)


def verify_2fa_pending_token(token: str) -> int:
    """Return the user_id encoded in a 2fa_pending token, or raise 401."""
    exc = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired login session")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "2fa_pending":
            raise exc
        return int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise exc


def create_refresh_token(user_id: int) -> str:
    import secrets
    raw = secrets.token_hex(32)
    expire = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    return raw, expire


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = credentials.credentials
    if token.startswith(_API_KEY_PREFIX):
        # Personal API key (scripts, AI agents): scope, blocked routes, IP allow-list and rate
        # limit are all enforced in there. See app/apikeys.py.
        return authenticate_api_key(request, token, db)
    exc = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "access":
            raise exc
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise exc

    user = db.query(User).filter(User.id == user_id, User.active == True).first()
    if not user or _revoked(payload, user):
        raise exc
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role.value != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return current_user


def create_portal_access_token(portal_user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode({"sub": str(portal_user_id), "exp": expire, "type": "portal", "ia": _now_ms()},
                      SECRET_KEY, algorithm=ALGORITHM)


def get_portal_account(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> ClientPortalUser:
    token = credentials.credentials
    exc = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        if payload.get("type") != "portal":
            raise exc
        portal_user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise exc

    pu = db.query(ClientPortalUser).filter(ClientPortalUser.id == portal_user_id, ClientPortalUser.active == True).first()
    if not pu or _revoked(payload, pu):
        raise exc
    return pu


def get_portal_user(pu: ClientPortalUser = Depends(get_portal_account)) -> ClientPortalUser:
    """A portal account that has replaced the password it was given. Until then it can only do that."""
    if pu.must_change_password:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Change your password first")
    return pu
