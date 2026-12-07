from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models.orm import AuthSession, SearchRecord, User
from app.models.schemas import (
    AdminUserOut,
    LoginRequest,
    ProfileUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])
admin_router = APIRouter(prefix="/api/admin", tags=["admin"])


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_admin=user.is_admin,
        is_active=user.is_active,
        created_at=datetime.fromtimestamp(user.created_at, tz=UTC),
        last_login_at=auth_service.as_utc(user.last_login_at),
    )


def _admin_user_out(user: User, search_count: int) -> AdminUserOut:
    return AdminUserOut(**user_out(user).model_dump(), search_count=search_count)


def _active_admin_count(session: Session) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.is_admin.is_(True), User.is_active.is_(True))
        )
        or 0
    )


@router.post("/login", response_model=UserOut)
def login(
    payload: LoginRequest,
    response: Response,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserOut:
    user = auth_service.authenticate(session, payload.email, payload.password)
    token = auth_service.start_session(session, user, settings)
    auth_service.set_session_cookie(response, token, settings)
    return user_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        auth_service.end_session(session, token)
    auth_service.clear_session_cookie(response, settings)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(auth_service.get_current_user)) -> UserOut:
    return user_out(user)


@router.patch("/me", response_model=UserOut)
def update_me(
    payload: ProfileUpdate,
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    user: User = Depends(auth_service.get_current_user),
) -> UserOut:
    if payload.display_name is not None:
        user.display_name = payload.display_name

    if payload.new_password is not None:
        if not auth_service.verify_password(payload.current_password or "", user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect.",
            )
        user.password_hash = auth_service.hash_password(payload.new_password)
        # Keep this browser logged in, revoke every other session for this account.
        current_token = request.cookies.get(settings.session_cookie_name)
        current_hash = auth_service.hash_token(current_token) if current_token else None
        session.execute(
            delete(AuthSession).where(
                AuthSession.user_id == user.id,
                AuthSession.token_hash != current_hash,
            )
        )

    session.commit()
    return user_out(user)


# --- Admin: manage logins ----------------------------------------------------


@admin_router.get("/users", response_model=list[AdminUserOut])
def list_users(
    session: Session = Depends(get_db),
    _admin: User = Depends(auth_service.require_admin),
) -> list[AdminUserOut]:
    rows = session.execute(
        select(User, func.count(SearchRecord.id))
        .outerjoin(SearchRecord, SearchRecord.user_id == User.id)
        .group_by(User.id)
        .order_by(User.created_at.desc(), User.id.desc())
    ).all()
    return [_admin_user_out(user, int(count)) for user, count in rows]


@admin_router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    session: Session = Depends(get_db),
    _admin: User = Depends(auth_service.require_admin),
) -> AdminUserOut:
    existing = session.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )
    user = auth_service.create_user(
        email=payload.email,
        display_name=payload.display_name,
        password=payload.password,
        is_admin=payload.is_admin,
    )
    session.add(user)
    session.commit()
    return _admin_user_out(user, 0)


@admin_router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    session: Session = Depends(get_db),
    admin: User = Depends(auth_service.require_admin),
) -> AdminUserOut:
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    updates = payload.model_dump(exclude_unset=True)
    if target.id == admin.id:
        if updates.get("is_active") is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot disable your own account.",
            )
        if updates.get("is_admin") is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot remove your own administrator role.",
            )

    losing_admin = (updates.get("is_admin") is False or updates.get("is_active") is False) and (
        target.is_admin and target.is_active
    )
    if losing_admin and _active_admin_count(session) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one active administrator must remain.",
        )

    if "display_name" in updates and updates["display_name"] is not None:
        target.display_name = updates["display_name"]
    if "is_admin" in updates and updates["is_admin"] is not None:
        target.is_admin = updates["is_admin"]
    if "is_active" in updates and updates["is_active"] is not None:
        target.is_active = updates["is_active"]
    if updates.get("password"):
        target.password_hash = auth_service.hash_password(updates["password"])
        # A password reset must not leave old sessions usable. An admin editing their
        # own password keeps the current session, since they are the one doing it.
        if target.id != admin.id:
            auth_service.delete_sessions_for_user(session, target.id)

    session.commit()
    search_count = (
        session.scalar(
            select(func.count()).select_from(SearchRecord).where(SearchRecord.user_id == target.id)
        )
        or 0
    )
    return _admin_user_out(target, int(search_count))


@admin_router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    session: Session = Depends(get_db),
    admin: User = Depends(auth_service.require_admin),
) -> None:
    target = session.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own account.",
        )
    if target.is_admin and target.is_active and _active_admin_count(session) <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one active administrator must remain.",
        )
    session.delete(target)
    session.commit()
