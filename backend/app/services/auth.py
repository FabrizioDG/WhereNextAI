from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models.orm import AuthSession, User
from app.models.schemas import normalize_email

logger = logging.getLogger(__name__)

DEFAULT_ADMIN_PASSWORD = "wherenext-admin"

# scrypt parameters for password hashing. They are fast enough for a local login
# (tens of milliseconds) and slow enough to make offline guessing expensive.
_SCRYPT_N = 1 << 14
_SCRYPT_R = 8
_SCRYPT_P = 1

# In-process login throttle. It is intentionally simple and resets on restart; it
# records failed attempts per email address, not per IP (no proxy trust needed).
_LOGIN_WINDOW_SECONDS = 300
_LOGIN_MAX_FAILURES = 5
_login_failures: dict[str, deque[float]] = defaultdict(deque)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n_raw, r_raw, p_raw, salt_hex, digest_hex = stored.split("$")
        n, r, p = int(n_raw), int(r_raw), int(p_raw)
        # Refuse absurd parameters from a tampered database instead of burning CPU.
        if scheme != "scrypt" or not (1 << 12) <= n <= (1 << 16):
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        digest = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected)
        )
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


# A real hash used to spend the same work on unknown emails, so login timing does
# not reveal whether an address exists.
_DUMMY_HASH = hash_password("wherenext-timing-equalizer")


def _now() -> int:
    return int(time.time())


def as_utc(timestamp: int | None) -> datetime | None:
    return datetime.fromtimestamp(timestamp, tz=UTC) if timestamp is not None else None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --- Login throttle ----------------------------------------------------------


def login_allowed(email: str) -> bool:
    attempts = _login_failures[email]
    cutoff = time.time() - _LOGIN_WINDOW_SECONDS
    while attempts and attempts[0] < cutoff:
        attempts.popleft()
    return len(attempts) < _LOGIN_MAX_FAILURES


def record_login_failure(email: str) -> None:
    _login_failures[email].append(time.time())


def clear_login_failures(email: str) -> None:
    _login_failures.pop(email, None)


# --- Accounts ----------------------------------------------------------------


def create_user(
    *,
    email: str,
    display_name: str,
    password: str,
    is_admin: bool = False,
    is_active: bool = True,
) -> User:
    now = _now()
    return User(
        email=normalize_email(email),
        display_name=display_name.strip(),
        password_hash=hash_password(password),
        is_admin=is_admin,
        is_active=is_active,
        created_at=now,
        last_login_at=None,
    )


def authenticate(session: Session, email: str, password: str) -> User:
    """Validate credentials or raise the same generic error for every failure mode."""
    normalized = normalize_email(email)
    if not login_allowed(normalized):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again in a few minutes.",
        )

    user = session.scalar(select(User).where(User.email == normalized))
    stored_hash = user.password_hash if user is not None else _DUMMY_HASH
    password_ok = verify_password(password, stored_hash)
    if user is None or not password_ok:
        record_login_failure(normalized)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "cookie"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is disabled. Ask an administrator to re-enable it.",
        )

    clear_login_failures(normalized)
    return user


def ensure_admin(session: Session, settings: Settings) -> User | None:
    """Create the bootstrap admin only when the database has no admin at all."""
    admin_count = session.scalar(
        select(func.count()).select_from(User).where(User.is_admin.is_(True))
    )
    if admin_count:
        return None

    email = normalize_email(settings.admin_email)
    password = settings.admin_password.get_secret_value() or DEFAULT_ADMIN_PASSWORD
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        user = create_user(
            email=email,
            display_name="Administrator",
            password=password,
            is_admin=True,
        )
        session.add(user)
        if password == DEFAULT_ADMIN_PASSWORD:
            logger.warning(
                "Bootstrap admin %s created with the default local password. "
                "Change it in the UI or set ADMIN_PASSWORD before exposing the app.",
                email,
            )
    else:
        # An account already existed with the configured bootstrap address: promote it.
        user.is_admin = True
        user.is_active = True
    session.commit()
    return user


# --- Sessions ----------------------------------------------------------------


def start_session(session: Session, user: User, settings: Settings) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    session.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    session.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            created_at=now,
            expires_at=now + settings.session_ttl_days * 86_400,
        )
    )
    user.last_login_at = now
    session.commit()
    return token


def resolve_session(session: Session, token: str) -> User | None:
    row = session.get(AuthSession, hash_token(token))
    if row is None:
        return None
    if row.expires_at <= _now():
        session.delete(row)
        session.commit()
        return None
    user = session.get(User, row.user_id)
    # Checking `is_active` here makes disabling an account take effect immediately,
    # without waiting for the session to expire.
    if user is None or not user.is_active:
        return None
    return user


def end_session(session: Session, token: str) -> None:
    session.execute(delete(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    session.commit()


def delete_sessions_for_user(session: Session, user_id: int) -> None:
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    session.commit()


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_days * 86_400,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.session_cookie_name, path="/")


# --- Dependencies ------------------------------------------------------------


def get_current_user(
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        user = resolve_session(session, token)
        if user is not None:
            return user
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated.",
        headers={"WWW-Authenticate": "cookie"},
    )


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return user
