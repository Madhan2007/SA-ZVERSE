from __future__ import annotations

import pytest

from app.core.config import Settings

_SECRET = "test-secret-key-at-least-32-chars-long!!"


def test_dev_callback_url_defaults_to_localhost() -> None:
    s = Settings(environment="development", jwt_secret_key=_SECRET)
    assert s.effective_auth_callback_url == "http://localhost:5173/auth/callback"


def test_prod_callback_url_uses_explicit_env_value() -> None:
    s = Settings(
        environment="production",
        jwt_secret_key=_SECRET,
        frontend_origin="https://zverse.example.com",
        frontend_auth_callback_url="https://zverse.example.com/auth/callback",
    )
    assert s.effective_auth_callback_url == "https://zverse.example.com/auth/callback"


def test_prod_callback_url_derives_from_valid_https_origin() -> None:
    s = Settings(
        environment="production",
        jwt_secret_key=_SECRET,
        frontend_origin="https://zverse.example.com",
    )
    assert s.effective_auth_callback_url == "https://zverse.example.com/auth/callback"


def test_prod_callback_url_rejects_localhost_default_and_explicit_localhost() -> None:
    s_default = Settings(environment="production", jwt_secret_key=_SECRET)
    with pytest.raises(ValueError, match="non-localhost FRONTEND_ORIGIN"):
        _ = s_default.effective_auth_callback_url

    s_explicit = Settings(
        environment="production",
        jwt_secret_key=_SECRET,
        frontend_origin="https://zverse.example.com",
        frontend_auth_callback_url="http://localhost:5173/auth/callback",
    )
    with pytest.raises(ValueError, match="must not point to localhost"):
        _ = s_explicit.effective_auth_callback_url
