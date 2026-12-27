"""Personal API keys (Settings > API Keys).

GET    /api/api-keys          — your keys; admins can pass ?all=true to see everyone's
POST   /api/api-keys          — create a key; the response is the only time the key itself is shown
DELETE /api/api-keys/{id}     — revoke a key (yours; admins: anyone's). The row is kept for the record.

These routes refuse API keys (app/apikeys.py BLOCKED_ROUTES): keys are managed from a signed-in session.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..timeutil import UtcDatetime
from .. import config
from ..apikeys import as_utc, generate_key, key_status, normalize_allowed_ips
from ..database import get_db
from ..models.models import ApiKey, User
from ..security import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api-keys", tags=["api-keys"])


def _require_enabled():
    if not config.FEATURE_API_KEYS:
        raise HTTPException(status_code=503, detail="This feature is disabled")


class ApiKeyCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    scope: Literal["read", "write", "full"] = "read"
    expires_in_days: int = Field(90, ge=1)
    allowed_ips: Optional[list[str]] = None


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    scope: str
    allowed_ips: list[str]
    status: str
    expires_at: UtcDatetime
    created_at: UtcDatetime
    last_used_at: Optional[UtcDatetime]
    last_used_ip: Optional[str]
    revoked_at: Optional[UtcDatetime]
    user_id: int
    user_name: str


class ApiKeyCreatedOut(ApiKeyOut):
    key: str  # shown once, never retrievable again


def _out(k: ApiKey, now: datetime) -> dict:
    return {
        "id": k.id, "name": k.name, "prefix": k.prefix, "scope": k.scope,
        "allowed_ips": k.allowed_ips.split(",") if k.allowed_ips else [],
        "status": key_status(k, now),
        "expires_at": as_utc(k.expires_at), "created_at": as_utc(k.created_at),
        "last_used_at": as_utc(k.last_used_at), "last_used_ip": k.last_used_ip,
        "revoked_at": as_utc(k.revoked_at),
        "user_id": k.user_id, "user_name": k.user.name if k.user else "",
    }


@router.get("", response_model=list[ApiKeyOut])
def list_api_keys(
    all: bool = Query(False, description="Admins only: list every user's keys"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_enabled()
    q = db.query(ApiKey)
    if not (all and current_user.role.value == "admin"):
        q = q.filter(ApiKey.user_id == current_user.id)
    now = datetime.now(timezone.utc)
    return [_out(k, now) for k in q.order_by(ApiKey.created_at.desc(), ApiKey.id.desc()).all()]


@router.post("", response_model=ApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
def create_api_key(
    body: ApiKeyCreateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_enabled()
    if body.expires_in_days > config.API_KEY_MAX_DAYS:
        raise HTTPException(status_code=422, detail=f"Keys can last at most {config.API_KEY_MAX_DAYS} days")
    try:
        allowed = normalize_allowed_ips(body.allowed_ips)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    now = datetime.now(timezone.utc)
    mine = db.query(ApiKey).filter(ApiKey.user_id == current_user.id, ApiKey.revoked_at.is_(None)).all()
    if sum(1 for k in mine if key_status(k, now) == "active") >= config.API_KEY_MAX_PER_USER:
        raise HTTPException(status_code=409,
                            detail=f"You already have {config.API_KEY_MAX_PER_USER} active keys; revoke one first")

    raw, prefix, digest = generate_key()
    k = ApiKey(
        user_id=current_user.id, name=body.name.strip(), prefix=prefix, key_hash=digest,
        scope=body.scope, allowed_ips=allowed,
        expires_at=now + timedelta(days=body.expires_in_days), created_at=now,
    )
    db.add(k)
    db.commit()
    db.refresh(k)
    logger.info("API key %s (id %s, %s) created by user %s", k.prefix, k.id, k.scope, current_user.id)
    return {**_out(k, now), "key": raw}


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_key(
    key_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_enabled()
    k = db.query(ApiKey).filter(ApiKey.id == key_id).first()
    if k is None or (k.user_id != current_user.id and current_user.role.value != "admin"):
        raise HTTPException(status_code=404, detail="API key not found")
    if k.revoked_at is None:
        k.revoked_at = datetime.now(timezone.utc)
        db.commit()
        logger.info("API key %s (id %s) revoked by user %s", k.prefix, k.id, current_user.id)
