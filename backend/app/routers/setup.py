import zlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..branding_validation import HexColor, ImageUrl
from ..database import get_db
from ..models.models import Branding, User, UserRole
from ..ratelimit import limiter
from ..security import hash_password

router = APIRouter(prefix="/setup", tags=["setup"])

_SETUP_LOCK_KEY = zlib.crc32(b"dispatch-setup-complete")  # fits Postgres's bigint advisory-lock key


class SetupBrandingIn(BaseModel):
    company_name: str = Field("Your Company", max_length=255)
    tagline: str = Field("", max_length=255)
    primary_color: HexColor = Field("#2563EB", max_length=20)
    accent_color: HexColor = Field("#F59E0B", max_length=20)
    logo_url: ImageUrl = ""


class SetupIn(BaseModel):
    name: str
    email: EmailStr
    password: str
    branding: SetupBrandingIn | None = None


def _admin_exists(db: Session) -> bool:
    return db.query(User).filter(User.role == UserRole.admin).first() is not None


@router.get("/status")
@limiter.limit("60/minute")
def setup_status(request: Request, db: Session = Depends(get_db)):
    return {"needs_setup": not _admin_exists(db)}


@router.post("/complete", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def setup_complete(request: Request, body: SetupIn, db: Session = Depends(get_db)):
    # Serialise concurrent setup calls: the transaction-level advisory lock is held until commit/rollback,
    # so a second request waits here and then sees the first admin in the check below.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SETUP_LOCK_KEY})
    if _admin_exists(db):
        raise HTTPException(status_code=409, detail="Setup already complete")

    if len(body.password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters")

    user = User(
        email=body.email,
        name=body.name,
        password_hash=hash_password(body.password),
        role=UserRole.admin,
    )
    db.add(user)

    if body.branding:
        b = db.query(Branding).filter(Branding.id == 1).first() or Branding(id=1)
        b.company_name = body.branding.company_name
        b.tagline = body.branding.tagline
        b.primary_color = body.branding.primary_color
        b.accent_color = body.branding.accent_color
        b.logo_url = body.branding.logo_url
        b.updated_at = datetime.now(timezone.utc)
        db.add(b)

    db.commit()
    return {"ok": True}
