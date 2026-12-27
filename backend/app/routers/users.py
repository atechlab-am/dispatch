from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.models import RefreshToken, User, UserRole
from ..schemas import UserOut
from ..security import get_current_user, require_admin, hash_password, hash_token, revoke_access_tokens

router = APIRouter(prefix="/users", tags=["users"])


class UserCreateIn(BaseModel):
    email: EmailStr
    name: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = "technician"


class UserUpdateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    email: EmailStr
    role: str
    active: bool
    password: str = Field("", max_length=128)   # empty = keep the current one

    @field_validator("password")
    @classmethod
    def _long_enough(cls, v: str) -> str:
        if v and len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=128)
    # The caller's own refresh token, if sent, is kept so this session survives; every other
    # session for the account is signed out.
    refresh_token: Optional[str] = Field(None, max_length=256)


def _revoke_refresh_tokens(db: Session, user_id: int, keep_token: Optional[str] = None) -> None:
    """Sign a user out everywhere: delete their refresh tokens (optionally sparing one) and refuse
    every access token issued so far. A caller who kept their refresh token gets a fresh access
    token on their next 401, so their own session carries on."""
    q = db.query(RefreshToken).filter(RefreshToken.user_id == user_id)
    if keep_token:
        q = q.filter(RefreshToken.token_hash != hash_token(keep_token))
    q.delete(synchronize_session=False)
    revoke_access_tokens(db, User, user_id)


class UserNameOut(BaseModel):
    id: int
    name: str
    active: bool
    model_config = {"from_attributes": True}


@router.get("/names", response_model=list[UserNameOut])
def list_user_names(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Who works here, for assigning and scheduling. Every member of staff may see it; the full list is for admins."""
    return db.query(User).order_by(User.name).all()


@router.get("", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    return db.query(User).order_by(User.created_at).all()


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreateIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    if db.query(User).filter(func.lower(User.email) == body.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email already registered")

    try:
        role = UserRole(body.role)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Invalid role: {body.role}")

    user = User(
        email=body.email,
        name=body.name,
        password_hash=hash_password(body.password),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_own_password(
    body: PasswordChangeIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from ..security import verify_password
    if not verify_password(body.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.password_hash = hash_password(body.new_password)
    _revoke_refresh_tokens(db, current_user.id, keep_token=body.refresh_token)
    db.commit()


@router.put("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdateIn,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    try:
        role = UserRole(body.role)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Invalid role: {body.role}")

    # Reject an email that already belongs to a different user (would violate the
    # unique constraint and surface as a 500 instead of a clean error).
    clash = db.query(User).filter(func.lower(User.email) == body.email.lower(), User.id != user_id).first()
    if clash:
        raise HTTPException(status_code=409, detail="Email already registered")

    # Prevent an admin from locking themselves out via the edit form.
    if user_id == current_user.id:
        if not body.active:
            raise HTTPException(status_code=400, detail="Cannot deactivate your own account")
        if role != UserRole.admin:
            raise HTTPException(status_code=400, detail="Cannot remove your own admin role")

    user.name = body.name
    user.email = body.email
    user.role = role
    was_active = user.active
    user.active = body.active
    if body.password:
        user.password_hash = hash_password(body.password)
    if body.password or (was_active and not body.active):
        _revoke_refresh_tokens(db, user.id)

    db.commit()
    db.refresh(user)
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own account")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.active = False
    _revoke_refresh_tokens(db, user.id)
    db.commit()
