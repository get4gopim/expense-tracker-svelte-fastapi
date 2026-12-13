import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_db
from .models import AppSession, User

SESSION_COOKIE = "expense_session"
CSRF_COOKIE = "csrf_token"


async def load_session(request: Request, db: AsyncSession) -> AppSession | None:
    if hasattr(request.state, "app_session"):
        return request.state.app_session
    session_id = request.cookies.get(SESSION_COOKIE)
    if not session_id:
        request.state.app_session = None
        return None
    row = await db.scalar(select(AppSession).where(AppSession.session_id == session_id))
    if row is not None and row.expires_at <= datetime.now(timezone.utc):
        await db.execute(delete(AppSession).where(AppSession.session_id == session_id))
        await db.commit()
        row = None
    request.state.app_session = row
    return row


async def get_current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    session_row = await load_session(request, db)
    if session_row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue.")
    user = await db.get(User, session_row.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue.")
    request.state.user = user
    return user


async def get_optional_user(request: Request, db: AsyncSession = Depends(get_db)) -> User | None:
    session_row = await load_session(request, db)
    if session_row is None:
        return None
    user = await db.get(User, session_row.user_id)
    if user is None or not user.is_active:
        return None
    request.state.user = user
    return user


async def csrf_protect(request: Request, db: AsyncSession = Depends(get_db)) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE, "")
    header_token = request.headers.get("x-csrf-token", "")
    if not cookie_token or not header_token or not secrets.compare_digest(cookie_token, header_token):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")

    settings = get_settings()
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in settings.trusted_origin_list:
        expected_host = request.headers.get("host", "")
        origin_host = origin.split("://", 1)[-1].split("/", 1)[0]
        if origin_host != expected_host:
            raise HTTPException(status_code=403, detail="Untrusted request origin.")

    session_row = await load_session(request, db)
    if session_row is not None and not secrets.compare_digest(session_row.csrf_token, cookie_token):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")


async def get_family_membership(user_id: int, db: AsyncSession):
    from .models import FamilyMembership

    return await db.scalar(select(FamilyMembership).where(FamilyMembership.user_id == user_id))


async def require_family_membership(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    membership = await get_family_membership(user.id, db)
    if membership is None:
        raise HTTPException(status_code=403, detail="Link your account to a family first.")
    return membership


def set_auth_cookies(response, session_id: str, csrf_token: str) -> None:
    settings = get_settings()
    common = {
        "secure": settings.secure_cookies,
        "samesite": "lax",
        "path": "/",
    }
    response.set_cookie(SESSION_COOKIE, session_id, httponly=True, max_age=settings.session_ttl_hours * 3600, **common)
    response.set_cookie(CSRF_COOKIE, csrf_token, httponly=False, max_age=settings.session_ttl_hours * 3600, **common)


def clear_auth_cookies(response) -> None:
    settings = get_settings()
    response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.secure_cookies, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=settings.secure_cookies, samesite="lax")


def session_expiry() -> datetime:
    settings = get_settings()
    return datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
