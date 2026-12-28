from __future__ import annotations

from functools import lru_cache

from fastapi import HTTPException, status
from supabase import Client, ClientOptions, create_client

from app.core.config import get_settings


@lru_cache
def _create_cached_client(url: str, key: str) -> Client:
    return create_client(url, key)


_PLACEHOLDER_URL_TOKENS = (
    "your-project-ref",
    "example.supabase.co",
    "<your",
    "placeholder",
)
_PLACEHOLDER_KEY_TOKENS = (
    "your-supabase",
    "your-service-role",
    "your-publishable",
    "<your",
    "placeholder",
)


def _is_invalid_supabase_config(url: str, key: str) -> bool:
    cleaned_url = (url or "").strip().lower()
    cleaned_key = (key or "").strip().lower()
    if not cleaned_url or not cleaned_key:
        return True
    if not (cleaned_url.startswith("https://") or cleaned_url.startswith("http://")):
        return True
    if any(token in cleaned_url for token in _PLACEHOLDER_URL_TOKENS):
        return True
    if any(token in cleaned_key for token in _PLACEHOLDER_KEY_TOKENS):
        return True
    return False


def get_supabase_client() -> Client:
    """Return a Supabase client authenticated with the backend Service Role Key."""
    settings = get_settings()
    if _is_invalid_supabase_config(
        settings.supabase_url, settings.supabase_service_role_key
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase is not configured. Please configure valid credentials.",
        )
    return _create_cached_client(
        settings.supabase_url,
        settings.supabase_service_role_key,
    )


def get_user_scoped_supabase_client(access_token: str) -> Client:
    """
    Return a non-cached Supabase client authenticated strictly as the caller's
    verified Supabase Auth JWT (using `SUPABASE_PUBLISHABLE_KEY`, never
    `SUPABASE_SERVICE_ROLE_KEY`), so PostgreSQL RPCs see `auth.uid()` and
    enforce `public.is_admin()` + RLS without bypassing authorization.
    """
    cleaned_token = (access_token or "").strip()
    if not cleaned_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required for user-scoped Supabase access.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    settings = get_settings()
    if _is_invalid_supabase_config(
        settings.supabase_url, settings.supabase_publishable_key
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase publishable key is not configured for user-scoped RPC execution.",
        )
    options = ClientOptions(
        headers={"Authorization": f"Bearer {cleaned_token}"},
        auto_refresh_token=False,
        persist_session=False,
    )
    return create_client(
        settings.supabase_url.strip(),
        settings.supabase_publishable_key.strip(),
        options=options,
    )


def get_ephemeral_public_supabase_client(*, flow_type: str | None = None) -> Client:
    """
    Return a brand-new, non-cached Supabase client configured strictly with
    `SUPABASE_PUBLISHABLE_KEY` (never `SUPABASE_SERVICE_ROLE_KEY`).

    Used for frontend-facing Auth operations (`sign_up`, `sign_in_with_password`)
    so concurrent requests can NEVER mutate or overwrite the shared service-role
    singleton's in-memory session or Authorization header.
    """
    settings = get_settings()
    if _is_invalid_supabase_config(
        settings.supabase_url, settings.supabase_publishable_key
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase publishable key is not configured for participant authentication.",
        )
    option_kwargs: dict[str, object] = {
        "auto_refresh_token": False,
        "persist_session": False,
    }
    if flow_type:
        option_kwargs["flow_type"] = flow_type
    options = ClientOptions(**option_kwargs)
    return create_client(
        settings.supabase_url.strip(),
        settings.supabase_publishable_key.strip(),
        options=options,
    )
