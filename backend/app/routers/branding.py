from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..timeutil import UtcDatetime
from ..branding_validation import HexColor, ImageUrl
from ..database import get_db
from ..models.models import Branding, User
from ..security import get_current_user, require_admin

router = APIRouter(prefix="/branding", tags=["branding"])


class BrandingIn(BaseModel):
    company_name: str = Field("Your Company", max_length=255)
    tagline: str = Field("", max_length=255)
    primary_color: HexColor = Field("#2563EB", max_length=20)
    accent_color: HexColor = Field("#F59E0B", max_length=20)
    text_color: HexColor = Field("#0D1B2A", max_length=20)
    muted_color: HexColor = Field("#5B6D82", max_length=20)
    on_color_text: HexColor = Field("#FFFFFF", max_length=20)
    logo_url: ImageUrl = ""
    favicon_url: ImageUrl = ""
    sidebar_dark: bool = True


class BrandingOut(BrandingIn):
    # Read side stays tolerant: rows saved before validation existed must still load.
    primary_color: str = ""
    accent_color: str = ""
    text_color: str = ""
    muted_color: str = ""
    on_color_text: str = ""
    logo_url: str = ""
    favicon_url: str = ""
    updated_at: UtcDatetime
    model_config = {"from_attributes": True}


def _get_or_create(db: Session) -> Branding:
    b = db.query(Branding).filter(Branding.id == 1).first()
    if not b:
        b = Branding(id=1)
        db.add(b)
        db.commit()
        db.refresh(b)
    return b


@router.get("", response_model=BrandingOut)
def get_branding(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return _get_or_create(db)


@router.put("", response_model=BrandingOut)
def update_branding(
    body: BrandingIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    b = _get_or_create(db)
    b.company_name = body.company_name
    b.tagline = body.tagline
    b.primary_color = body.primary_color
    b.accent_color = body.accent_color
    b.text_color = body.text_color
    b.muted_color = body.muted_color
    b.on_color_text = body.on_color_text
    b.logo_url = body.logo_url
    b.favicon_url = body.favicon_url
    b.sidebar_dark = body.sidebar_dark
    b.updated_at = datetime.now(timezone.utc)
    b.updated_by = current_user.id
    db.commit()
    db.refresh(b)
    return b
