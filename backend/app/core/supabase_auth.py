"""
Supabase Auth JWT verification and role-based authorization dependencies for FastAPI.

Prepared alongside the legacy FastAPI JWT implementation (`app/core/auth.py`).
Does NOT connect to any live Supabase project until configured and explicitly enabled.

Key security guarantees:
- NEVER decodes tokens without cryptographic signature verification.
- NEVER uses the legacy FastAPI `JWT_SECRET_KEY` to verify Supabase-issued tokens.
- Supports asymmetric Supabase JWKS keys (ES256 / RS256 / EdDSA via PyJWKClient)
  and optional legacy HS256 (`SUPABASE_JWT_SECRET`).
- Validates signature, `exp`, `iss`, `aud`, and UUID `sub`.
- Resolves authoritative role strictly from `public.user_roles` (never trusts
  `user_metadata.role` or any frontend-supplied role).
"""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Any, Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.core.config import Settings, get_settings
from app.services.supabase_client import get_supabase_client

bearer_scheme = HTTPBearer(auto_error=False)

ASYMMETRIC_ALGORITHMS = {"ES256", "ES384", "RS256", "RS384", "EdDSA"}
SYMMETRIC_ALGORITHMS = {"HS256"}
ALLOWED_APP_ROLES = {"participant", "evaluator", "admin"}
BLOCKED_ACCOUNT_STATUSES = {"suspended", "disabled", "inactive", "banned"}


@lru_cache(maxsize=4)
def _get_cached_jwk_client(jwks_url: str) -> PyJWKClient:
    """Return a cached PyJWKClient that caches signing keys in memory."""
    return PyJWKClient(jwks_url, cache_keys=True, lifespan=3600)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _is_valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _validate_token_claims(payload: dict[str, Any]) -> str:
    sub = str(payload.get("sub") or "").strip()
    if not sub or not _is_valid_uuid(sub):
        raise _unauthorized("Authentication token is missing a valid user subject.")
    return sub


def verify_supabase_access_token(
    token: str,
    settings: Settings | None = None,
    *,
    jwk_client: Any | None = None,
) -> dict[str, Any]:
    """
    Cryptographically verify a Supabase Auth access token (Bearer JWT).

    - Asymmetric tokens (`ES256`/`ES384`/`RS256`/`RS384`/`EdDSA`): verified against
      Supabase JWKS (`effective_supabase_jwks_url`).
    - Symmetric tokens (`HS256`): verified strictly against `SUPABASE_JWT_SECRET`
      (never against legacy `JWT_SECRET_KEY`).
    - Rejects `none` and all other unexpected algorithms.
    """
    cfg = settings or get_settings()
    if not token or not token.strip():
        raise _unauthorized("Authentication token is missing.")

    issuer = cfg.supabase_issuer
    audience = cfg.supabase_jwt_audience.strip() or "authenticated"
    if not issuer:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable. Please try again later.",
        )

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise _unauthorized("Invalid authentication token header.") from exc

    alg = str(header.get("alg") or "")
    if alg in ASYMMETRIC_ALGORITHMS:
        jwks_url = cfg.effective_supabase_jwks_url
        if not jwks_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication is temporarily unavailable. Please try again later.",
            )
        client = jwk_client or _get_cached_jwk_client(jwks_url)
        try:
            signing_key = client.get_signing_key_from_jwt(token)
            key = signing_key.key
        except Exception as exc:
            raise _unauthorized("Unable to verify authentication token signing key.") from exc
        allowed_algs = [alg]
    elif alg in SYMMETRIC_ALGORITHMS:
        sb_secret = cfg.supabase_jwt_secret.strip()
        if not sb_secret:
            raise _unauthorized(
                "HS256 Supabase token verification is not configured on the backend."
            )
        key = sb_secret
        allowed_algs = ["HS256"]
    else:
        raise _unauthorized("Unsupported authentication token algorithm.")

    try:
        payload = jwt.decode(
            token,
            key=key,
            algorithms=allowed_algs,
            audience=audience,
            issuer=issuer,
            options={
                "require": ["sub", "exp", "iss", "aud"],
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Authentication token has expired.") from exc
    except jwt.InvalidAudienceError as exc:
        raise _unauthorized("Invalid authentication token audience.") from exc
    except jwt.InvalidIssuerError as exc:
        raise _unauthorized("Invalid authentication token issuer.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Invalid authentication token.") from exc

    _validate_token_claims(payload)
    return payload


def _fetch_profile_and_roles(user_id: str) -> tuple[dict[str, Any] | None, list[str]]:
    supabase = get_supabase_client()

    profile_res = (
        supabase.table("profiles")
        .select(
            "id, full_name, account_status, accepted_terms, accepted_at, created_at, updated_at"
        )
        .eq("id", user_id)
        .limit(1)
        .execute()
    )
    profile = profile_res.data[0] if profile_res.data else None

    roles_res = (
        supabase.table("user_roles")
        .select("user_id, role, created_at")
        .eq("user_id", user_id)
        .execute()
    )
    roles = [
        str(row.get("role") or "").strip().lower()
        for row in (roles_res.data or [])
        if str(row.get("role") or "").strip().lower() in ALLOWED_APP_ROLES
    ]
    return profile, roles


def _pick_primary_role(roles: list[str]) -> str:
    # Deterministic precedence if a user holds multiple assigned roles in user_roles.
    for candidate in ("admin", "evaluator", "participant"):
        if candidate in roles:
            return candidate
    return ""


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Resolve the authenticated Supabase Auth user and authoritative DB role(s).
    Never trusts roles supplied in request bodies or JWT `user_metadata`.
    """
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized("Authentication required. Provide a valid Bearer token.")

    claims = verify_supabase_access_token(credentials.credentials, settings=settings)
    user_id = str(claims["sub"])
    profile, roles = _fetch_profile_and_roles(user_id)

    if profile:
        acct_status = str(profile.get("account_status") or "").strip().lower()
        if acct_status in BLOCKED_ACCOUNT_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is currently disabled or suspended.",
            )

    if not roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No authorized application role is assigned to this account.",
        )

    primary_role = _pick_primary_role(roles)
    email = str(claims.get("email") or "").strip()
    full_name = str((profile or {}).get("full_name") or "").strip()

    return {
        "id": user_id,
        "email": email,
        "username": email or user_id,
        "full_name": full_name,
        "role": primary_role,
        "roles": sorted(set(roles)),
        "account_status": (profile or {}).get("account_status"),
        "accepted_terms": bool((profile or {}).get("accepted_terms", False)),
        "accepted_at": (profile or {}).get("accepted_at"),
        "auth_provider": "supabase",
    }


def require_roles(*allowed_roles: str) -> Callable[..., Any]:
    """Require the authenticated Supabase user to possess at least one allowed role."""
    normalized = {role.strip().lower() for role in allowed_roles}

    async def _role_guard(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        assigned = set(current_user.get("roles") or [])
        if current_user.get("role"):
            assigned.add(str(current_user["role"]).lower())
        if not assigned.intersection(normalized):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required role: {', '.join(sorted(normalized))}.",
            )
        return current_user

    return _role_guard


require_participant = require_roles("participant")
require_evaluator = require_roles("evaluator")
require_admin = require_roles("admin")
