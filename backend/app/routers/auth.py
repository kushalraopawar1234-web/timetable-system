"""Phase 8: JWT auth with Admin / HOD / Teacher roles."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import User
from ..schemas import LoginRequest, TokenResponse, UserIn, UserRead
from ..security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise ApiError("INVALID_CREDENTIALS", "Email or password is incorrect.", 401)
    if not user.is_active:
        raise ApiError("ACCOUNT_DISABLED", "This account is disabled.", 403)
    token = create_access_token(user)
    return TokenResponse(
        access_token=token, role=user.role, name=user.name, email=user.email
    )


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)):
    return user


@router.get("/users", response_model=list[UserRead])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    return list(db.scalars(select(User).order_by(User.id)))


@router.post("/users", response_model=UserRead, status_code=201)
def create_user(
    payload: UserIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    user = User(
        email=payload.email.lower().strip(),
        name=payload.name,
        role=payload.role,
        department_id=payload.department_id,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError("CONFLICT", "A user with this email already exists.", 409) from exc
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    user = db.get(User, user_id)
    if user is None:
        raise ApiError("NOT_FOUND", "User not found.", 404)
    if "role" in payload:
        if payload["role"] not in {"admin", "hod", "teacher"}:
            raise ApiError("VALIDATION_ERROR", "role must be admin, hod or teacher.", 422)
        user.role = payload["role"]
    if "is_active" in payload:
        user.is_active = bool(payload["is_active"])
    if "password" in payload:
        if len(str(payload["password"])) < 8:
            raise ApiError("VALIDATION_ERROR", "password must be at least 8 characters.", 422)
        user.password_hash = hash_password(str(payload["password"]))
    db.commit()
    db.refresh(user)
    return user
