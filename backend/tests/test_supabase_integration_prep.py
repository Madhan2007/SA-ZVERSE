"""
Offline unit tests for Supabase Auth verification and teammate-schema repository prep.

Uses ONLY ephemeral in-memory RSA keys, HS256 secrets, and fake table stores.
Does NOT connect to any live Supabase project (neither avjezfukuimxmjibcwaw nor gpejmqyckrvuizpvmdsm).
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.supabase_auth import verify_supabase_access_token
from app.main import app
from app.repositories.teammate_schema import (
    SchemaVerificationRequired,
    TeammateDatabase,
    fetch_all_rows,
)

FAKE_SUPABASE_URL = "https://mock-prep.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SB_JWT_SECRET = "supabase-test-hs256-secret-distinct-from-legacy-32chars"
FAKE_LEGACY_SECRET = "legacy-fastapi-jwt-secret-must-never-verify-supabase-32c"
TEST_USER_ID = str(uuid.uuid4())


def _make_settings(**overrides) -> Settings:
    defaults = {
        "environment": "development",
        "jwt_secret_key": FAKE_LEGACY_SECRET,
        "auth_mode": "supabase",
        "supabase_url": FAKE_SUPABASE_URL,
        "supabase_service_role_key": "fake-service-role-key-for-tests",
        "supabase_jwt_audience": "authenticated",
        "supabase_jwt_secret": FAKE_SB_JWT_SECRET,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


def _fake_jwk_client(public_key):
    class _FakeSigningKey:
        key = public_key

    class _FakeJWKClient:
        def get_signing_key_from_jwt(self, _token: str):
            return _FakeSigningKey()

    return _FakeJWKClient()


def _base_claims(
    *,
    sub: str = TEST_USER_ID,
    iss: str = FAKE_ISSUER,
    aud: str = "authenticated",
    exp_offset: int = 3600,
    extra: dict | None = None,
) -> dict:
    now = int(time.time())
    claims = {
        "sub": sub,
        "email": "user@example.com",
        "iss": iss,
        "aud": aud,
        "iat": now,
        "exp": now + exp_offset,
    }
    if extra:
        claims.update(extra)
    return claims


def test_supabase_jwks_rs256_verification_valid_and_invalid() -> None:
    priv, pub = _make_rsa_keypair()
    other_priv, _ = _make_rsa_keypair()
    settings = _make_settings(supabase_jwt_secret="")
    jwk_client = _fake_jwk_client(pub)

    # Valid RS256 token passes
    valid_token = jwt.encode(_base_claims(), priv, algorithm="RS256", headers={"kid": "k1"})
    claims = verify_supabase_access_token(valid_token, settings=settings, jwk_client=jwk_client)
    assert claims["sub"] == TEST_USER_ID

    # Wrong signature rejected
    bad_sig = jwt.encode(_base_claims(), other_priv, algorithm="RS256", headers={"kid": "k1"})
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(bad_sig, settings=settings, jwk_client=jwk_client)
    assert exc.value.status_code == 401

    # Expired token rejected
    expired = jwt.encode(
        _base_claims(exp_offset=-60), priv, algorithm="RS256", headers={"kid": "k1"}
    )
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(expired, settings=settings, jwk_client=jwk_client)
    assert exc.value.status_code == 401

    # Wrong issuer rejected
    bad_iss = jwt.encode(
        _base_claims(iss="https://evil.example/auth/v1"),
        priv,
        algorithm="RS256",
        headers={"kid": "k1"},
    )
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(bad_iss, settings=settings, jwk_client=jwk_client)
    assert exc.value.status_code == 401

    # Wrong audience rejected
    bad_aud = jwt.encode(
        _base_claims(aud="anon"),
        priv,
        algorithm="RS256",
        headers={"kid": "k1"},
    )
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(bad_aud, settings=settings, jwk_client=jwk_client)
    assert exc.value.status_code == 401

    # Invalid non-UUID sub rejected
    bad_sub = jwt.encode(
        _base_claims(sub="not-a-uuid"),
        priv,
        algorithm="RS256",
        headers={"kid": "k1"},
    )
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(bad_sub, settings=settings, jwk_client=jwk_client)
    assert exc.value.status_code == 401


def test_supabase_hs256_never_accepts_legacy_fastapi_secret_or_alg_none() -> None:
    settings = _make_settings()

    # Valid token signed with dedicated SUPABASE_JWT_SECRET passes
    good_hs = jwt.encode(_base_claims(), FAKE_SB_JWT_SECRET, algorithm="HS256")
    assert verify_supabase_access_token(good_hs, settings=settings)["sub"] == TEST_USER_ID

    # Token signed with legacy FastAPI JWT_SECRET_KEY MUST be rejected
    legacy_signed = jwt.encode(_base_claims(), FAKE_LEGACY_SECRET, algorithm="HS256")
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(legacy_signed, settings=settings)
    assert exc.value.status_code == 401

    # Unsigned alg=none token MUST be rejected
    unsigned = jwt.encode(_base_claims(), None, algorithm="none")
    with pytest.raises(HTTPException) as exc:
        verify_supabase_access_token(unsigned, settings=settings)
    assert exc.value.status_code == 401


class _RangeFakeQuery:
    def __init__(self, store: dict[str, list[dict]], table_name: str) -> None:
        self.store = store
        self.table_name = table_name
        self._filters: list[tuple[str, object]] = []
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None
        self._op = "select"
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        return self

    def execute(self):
        rows = self.store.setdefault(self.table_name, [])
        if self._op == "select":
            matched = [
                r
                for r in rows
                if all(str(r.get(col)) == str(val) for col, val in self._filters)
            ]
            if self._range is not None:
                s, e = self._range
                matched = matched[s : e + 1]
            elif self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            row = {"id": self._payload.get("id") or str(uuid.uuid4()), **self._payload}
            rows.append(row)
            return SimpleNamespace(data=[row])
        if self._op == "update":
            updated = []
            for row in rows:
                if all(str(row.get(col)) == str(val) for col, val in self._filters):
                    row.update(self._payload)
                    updated.append(row)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _RangeFakeSupabase:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _RangeFakeQuery:
        return _RangeFakeQuery(self.store, name)


def test_supabase_me_uses_user_roles_table_and_ignores_forged_metadata() -> None:
    store = {
        "profiles": [
            {
                "id": TEST_USER_ID,
                "full_name": "Real Participant",
                "account_status": "active",
                "created_at": "2026-12-26T00:00:00Z",
                "updated_at": "2026-12-26T00:00:00Z",
            }
        ],
        "user_roles": [
            {
                "user_id": TEST_USER_ID,
                "role": "participant",
                "created_at": "2026-12-26T00:00:00Z",
            }
        ],
    }
    fake_sb = _RangeFakeSupabase(store)
    settings = _make_settings()
    forged_token = jwt.encode(
        _base_claims(extra={"user_metadata": {"role": "admin"}}),
        FAKE_SB_JWT_SECRET,
        algorithm="HS256",
    )

    client = TestClient(app)
    app.dependency_overrides.clear()
    from app.core.config import get_settings

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb):
            # Missing Bearer rejected
            assert client.get("/api/auth/supabase/me").status_code == 401

            # Forged user_metadata.role=admin is IGNORED; DB role 'participant' wins
            resp = client.get(
                "/api/auth/supabase/me",
                headers={"Authorization": f"Bearer {forged_token}"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["role"] == "participant"
            assert body["roles"] == ["participant"]
            assert body["full_name"] == "Real Participant"
            assert body["accepted_terms"] is False
            assert body["accepted_at"] is None
            assert body["auth_provider"] == "supabase"

            # Suspended account blocked with 403
            store["profiles"][0]["account_status"] = "suspended"
            assert (
                client.get(
                    "/api/auth/supabase/me",
                    headers={"Authorization": f"Bearer {forged_token}"},
                ).status_code
                == 403
            )

            # User with no role row blocked with 403
            store["profiles"][0]["account_status"] = "active"
            store["user_roles"] = []
            assert (
                client.get(
                    "/api/auth/supabase/me",
                    headers={"Authorization": f"Bearer {forged_token}"},
                ).status_code
                == 403
            )
    finally:
        app.dependency_overrides.clear()


def test_teammate_repositories_pagination_and_unconfirmed_guards() -> None:
    store = {
        "team_members": [
            {
                "team_id": f"t-{i // 4}",
                "participant_id": f"p-{i}",
                "member_role": "leader" if i % 4 == 0 else "member",
                "joined_at": "2026-12-26T00:00:00Z",
            }
            for i in range(1250)
        ],
        "teams": [],
        "projects": [],
        "evaluations": [],
        "rankings": [],
    }
    fake_sb = _RangeFakeSupabase(store)
    db = TeammateDatabase(fake_sb)

    # fetch_all_rows / list_all retrieves all 1,250 rows (>1,000 PostgREST default cap)
    members = db.team_members.list_all(page_size=500)
    assert len(members) == 1250
    assert len(fetch_all_rows(fake_sb, "team_members", "participant_id", page_size=400)) == 1250

    # Confirmed payload succeeds
    created_team = db.teams.create(
        {
            "team_name": "Vector Agents",
            "college_name": "Demo College",
            "department": "CSE",
        }
    )
    assert created_team is not None
    assert db.teams.get_by_id(created_team["id"])["team_name"] == "Vector Agents"

    # Unconfirmed column names are rejected loudly instead of guessing schema
    with pytest.raises(ValueError, match="Unconfirmed column"):
        db.teams.create({"team_name": "Bad", "leader_id": "x"})

    # All 26 tables from migrations 001–018 are now mapped and reject unknown columns loudly
    with pytest.raises(ValueError, match="Unconfirmed column"):
        db.evaluator_assignments.update("a1", {"bogus_col": "x"})
    with pytest.raises(ValueError, match="Unconfirmed column"):
        db.evaluation_scores.create({"evaluation_id": "e1", "bogus_col": 1})
    with pytest.raises(ValueError, match="Unconfirmed column"):
        db.project_links.create({"project_id": "p1", "link_type": "github", "bogus_col": "x"})
    assert SchemaVerificationRequired("future_table").table_name == "future_table"


def test_supabase_accepted_terms_read_and_persistence() -> None:
    other_user_id = str(uuid.uuid4())
    store = {
        "profiles": [
            {
                "id": TEST_USER_ID,
                "full_name": "Participant One",
                "account_status": "active",
                "accepted_terms": False,
                "accepted_at": None,
                "created_at": "2026-12-26T00:00:00Z",
                "updated_at": "2026-12-26T00:00:00Z",
            },
            {
                "id": other_user_id,
                "full_name": "Participant Two",
                "account_status": "active",
                "accepted_terms": False,
                "accepted_at": None,
                "created_at": "2026-12-26T00:00:00Z",
                "updated_at": "2026-12-26T00:00:00Z",
            },
        ],
        "user_roles": [
            {
                "user_id": TEST_USER_ID,
                "role": "participant",
                "created_at": "2026-12-26T00:00:00Z",
            },
            {
                "user_id": other_user_id,
                "role": "participant",
                "created_at": "2026-12-26T00:00:00Z",
            },
        ],
        "users": [],
    }
    fake_sb = _RangeFakeSupabase(store)
    settings = _make_settings()
    token = jwt.encode(_base_claims(), FAKE_SB_JWT_SECRET, algorithm="HS256")
    legacy_token = jwt.encode(_base_claims(), FAKE_LEGACY_SECRET, algorithm="HS256")
    headers = {"Authorization": f"Bearer {token}"}

    from datetime import datetime, timezone
    from app.core.config import get_settings

    client = TestClient(app)
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        with (
            patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb),
            patch("app.routers.auth.get_supabase_client", return_value=fake_sb),
        ):
            # 1. Unauthenticated and legacy-signed tokens rejected without mutating profiles
            assert client.get("/api/auth/supabase/me").status_code == 401
            assert (
                client.post(
                    "/api/auth/acceptance",
                    json={"brochure_version": "v1", "rules_version": "v1"},
                ).status_code
                == 401
            )
            assert (
                client.post(
                    "/api/auth/acceptance",
                    headers={"Authorization": f"Bearer {legacy_token}"},
                    json={"brochure_version": "v1", "rules_version": "v1"},
                ).status_code
                == 401
            )
            assert store["profiles"][0]["accepted_terms"] is False
            assert store["profiles"][0]["accepted_at"] is None

            # 2. Before acceptance: accepted_terms is False, accepted_at is None
            me_before = client.get("/api/auth/supabase/me", headers=headers)
            assert me_before.status_code == 200
            assert me_before.json()["accepted_terms"] is False
            assert me_before.json()["accepted_at"] is None

            # 3. Persist acceptance strictly for authenticated user; ignore spoofed target ID & timestamp
            spoofed_ts = "2000-01-01T00:00:00+00:00"
            before_utc = datetime.now(timezone.utc)
            accept_resp = client.post(
                "/api/auth/acceptance",
                headers=headers,
                json={
                    "identity": {"id": other_user_id, "user_id": other_user_id},
                    "user_id": other_user_id,
                    "id": other_user_id,
                    "brochure_version": "v1",
                    "rules_version": "v1",
                    "accepted_at": spoofed_ts,
                },
            )
            after_utc = datetime.now(timezone.utc)
            assert accept_resp.status_code == 200
            accept_body = accept_resp.json()
            assert accept_body["accepted"] is True
            assert accept_body["accepted_terms"] is True
            assert accept_body["user_id"] == TEST_USER_ID
            assert accept_body["brochure_version"] == "v1"
            assert accept_body["rules_version"] == "v1"
            assert accept_body["accepted_at"] != spoofed_ts
            parsed_ts = datetime.fromisoformat(accept_body["accepted_at"])
            assert parsed_ts.tzinfo is not None
            assert before_utc <= parsed_ts <= after_utc

            # Verify DB persistence: only authenticated user's profile updated, legacy users untouched
            assert store["profiles"][0]["accepted_terms"] is True
            assert store["profiles"][0]["accepted_at"] == accept_body["accepted_at"]
            assert store["profiles"][1]["accepted_terms"] is False
            assert store["profiles"][1]["accepted_at"] is None
            assert store["users"] == []

            # 4. After acceptance: GET /api/auth/supabase/me returns accepted_terms True & accepted_at
            me_after = client.get("/api/auth/supabase/me", headers=headers)
            assert me_after.status_code == 200
            assert me_after.json()["accepted_terms"] is True
            assert me_after.json()["accepted_at"] == accept_body["accepted_at"]

            # 5. Suspended account still blocked with 403 on acceptance
            store["profiles"][0]["account_status"] = "suspended"
            assert (
                client.post(
                    "/api/auth/acceptance",
                    headers=headers,
                    json={"brochure_version": "v1", "rules_version": "v1"},
                ).status_code
                == 403
            )

            # 6. Account with no role row blocked with 403 on acceptance
            store["profiles"][0]["account_status"] = "active"
            saved_roles = store["user_roles"]
            store["user_roles"] = []
            assert (
                client.post(
                    "/api/auth/acceptance",
                    headers=headers,
                    json={"brochure_version": "v1", "rules_version": "v1"},
                ).status_code
                == 403
            )

            # 7. Missing profiles row returns 404 (never falsely reports accepted: True)
            store["user_roles"] = saved_roles
            store["profiles"] = [store["profiles"][1]]
            missing_resp = client.post(
                "/api/auth/acceptance",
                headers=headers,
                json={"brochure_version": "v1", "rules_version": "v1"},
            )
            assert missing_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
