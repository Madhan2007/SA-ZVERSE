from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.services.supabase_client import get_supabase_client

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    user: dict[str, Any],
    settings: Settings | None = None,
    expires_minutes: int | None = None,
) -> str:
    """Issue a signed JWT compatible with Authorization: Bearer <token>."""
    cfg = settings or get_settings()
    ttl = expires_minutes if expires_minutes is not None else cfg.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user["id"]),
        "email": user.get("email"),
        "username": user.get("username") or user.get("email"),
        "role": str(user.get("role", "participant")).lower(),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret_key, algorithm=cfg.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            cfg.jwt_secret_key,
            algorithms=[cfg.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is missing subject.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def _fetch_user_by_id(user_id: str) -> dict[str, Any]:
    supabase = get_supabase_client()
    response = (
        supabase.table("users")
        .select("id, email, username, full_name, role, accepted_terms, accepted_at, created_at")
        .eq("id", user_id)
        .limit(1)
        .execute()
    )
    rows = response.data or []
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user account no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return rows[0]


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Strictly require and resolve the authenticated user from a Bearer JWT.

    Dispatches by `AUTH_MODE`:
    - `legacy` (default): verifies FastAPI HS256 JWT against `public.users`.
    - `supabase`: cryptographically verifies Supabase Auth access token via JWKS
      (or separate `SUPABASE_JWT_SECRET`) and resolves roles strictly from
      `public.user_roles` + `public.profiles`. Never falls back to legacy secret.
    """
    if settings.auth_mode.lower() == "supabase":
        from app.core.supabase_auth import get_current_user as get_supabase_current_user

        return await get_supabase_current_user(
            credentials=credentials,
            settings=settings,
        )

    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials, settings=settings)
    return _fetch_user_by_id(str(payload["sub"]))


def require_roles(*allowed_roles: str) -> Callable[..., Any]:
    """Dependency enforcing that the authenticated user has one of the allowed roles."""
    normalized = {role.lower() for role in allowed_roles}

    async def _role_guard(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        assigned: set[str] = set()
        primary = str(current_user.get("role") or "").strip().lower()
        if primary:
            assigned.add(primary)
        for item in current_user.get("roles") or []:
            cleaned = str(item or "").strip().lower()
            if cleaned:
                assigned.add(cleaned)
        if not assigned.intersection(normalized):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required role: {', '.join(sorted(normalized))}.",
            )
        return current_user

    return _role_guard
