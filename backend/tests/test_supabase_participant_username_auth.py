from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.routers import auth as auth_router

PART_ID = "11111111-1111-1111-1111-111111111111"
PART2_ID = "33333333-3333-3333-3333-333333333333"
EVAL_ID = "22222222-2222-2222-2222-222222222222"


def _make_settings(auth_mode: str = "supabase") -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="test-legacy-secret-key-32-chars-minimum!!",
        auth_mode=auth_mode,
        supabase_url="https://fake-project.supabase.co",
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_publishable_key="fake-publishable-key-for-tests",
    )


def _sql_like_to_regex(pattern: str):
    import re

    out = ["^"]
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            out.append(re.escape(pattern[i + 1]))
            i += 2
        elif ch == "%":
            out.append(".*")
            i += 1
        elif ch == "_":
            out.append(".")
            i += 1
        else:
            out.append(re.escape(ch))
            i += 1
    out.append("$")
    return re.compile("".join(out), re.IGNORECASE)


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
        self._op = "select"
        self._payload = None
        self._filters: list[tuple[str, str, object]] = []
        self._limit: int | None = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload: dict):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload: dict):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def eq(self, col: str, val: object):
        self._filters.append(("eq", col, val))
        return self

    def ilike(self, col: str, val: object):
        self._filters.append(("ilike", col, val))
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            rv = row.get(col)
            if op == "eq" and str(rv) != str(val):
                return False
            if op == "ilike":
                rx = _sql_like_to_regex(str(val or ""))
                if not rx.match(str(rv or "")):
                    return False
        return True

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            if self.table == "participant_usernames":
                new_u = str(self._payload.get("username") or "").lower()
                if any(str(r.get("username") or "").lower() == new_u for r in rows):
                    raise Exception("23505 duplicate key value violates unique constraint")
            rows.append(dict(self._payload))
            return SimpleNamespace(data=[dict(self._payload)])
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeServiceAdminAuth:
    """Service-role admin auth: MUST NEVER have sign_up / sign_in_with_password called."""

    def __init__(self, users_by_id: dict[str, dict]) -> None:
        self.users_by_id = users_by_id
        self.deleted_ids: list[str] = []
        self.admin = SimpleNamespace(
            get_user_by_id=self._get_user_by_id,
            delete_user=self._delete_user,
        )

    def _get_user_by_id(self, uid: str):
        u = self.users_by_id.get(uid)
        if not u:
            return SimpleNamespace(user=None)
        return SimpleNamespace(user=SimpleNamespace(id=uid, email=u["email"]))

    def _delete_user(self, uid: str):
        self.deleted_ids.append(uid)
        self.users_by_id.pop(uid, None)

    def sign_up(self, _params: dict):
        raise AssertionError("sign_up MUST NOT be called on the shared service-role singleton!")

    def sign_in_with_password(self, _params: dict):
        raise AssertionError(
            "sign_in_with_password MUST NOT be called on the shared service-role singleton!"
        )


class _FakeEphemeralPublicAuth:
    def __init__(self, users_by_id: dict[str, dict]) -> None:
        self.users_by_id = users_by_id

    def sign_up(self, params: dict):
        email = params["email"].lower()
        if any(u["email"].lower() == email for u in self.users_by_id.values()):
            raise Exception("User already registered")
        uid = str(uuid.uuid4())
        self.users_by_id[uid] = {
            "id": uid,
            "email": email,
            "password": params["password"],
        }
        return SimpleNamespace(
            user=SimpleNamespace(id=uid, email=email),
            session=None,
        )

    def sign_in_with_password(self, params: dict):
        email = params["email"].lower()
        password = params["password"]
        for uid, u in self.users_by_id.items():
            if u["email"].lower() == email and u["password"] == password:
                return SimpleNamespace(
                    session=SimpleNamespace(
                        access_token=f"tok-{uid}",
                        refresh_token=f"ref-{uid}",
                        expires_in=3600,
                    )
                )
        raise Exception("Invalid login credentials")


class _FakeServiceSupabase:
    def __init__(self, store: dict, users_by_id: dict) -> None:
        self.store = store
        self.auth = _FakeServiceAdminAuth(users_by_id)

    def table(self, name: str):
        return _FakeQuery(self.store, name)


@pytest.fixture()
def username_env():
    auth_router._RATE_LIMIT_HITS.clear()
    store = {
        "participant_usernames": [
            {"user_id": PART_ID, "username": "Shruthi"},
            {"user_id": PART2_ID, "username": "axb"},
        ],
        "user_roles": [
            {"user_id": PART_ID, "role": "participant"},
            {"user_id": PART2_ID, "role": "participant"},
            {"user_id": EVAL_ID, "role": "evaluator"},
        ],
        "profiles": [
            {"id": PART_ID, "full_name": "Shruthi", "accepted_terms": True, "accepted_at": None},
            {"id": PART2_ID, "full_name": "User AXB", "accepted_terms": True, "accepted_at": None},
        ],
    }
    users = {
        PART_ID: {"id": PART_ID, "email": "shruthi.private@example.com", "password": "Password1"},
        PART2_ID: {"id": PART2_ID, "email": "axb.private@example.com", "password": "Password2"},
        EVAL_ID: {"id": EVAL_ID, "email": "eval@example.com", "password": "Password1"},
    }
    fake_sb = _FakeServiceSupabase(store, users)
    ephemeral_created: list[object] = []

    def _new_ephemeral(*_args, **_kwargs):
        client_obj = SimpleNamespace(auth=_FakeEphemeralPublicAuth(users))
        ephemeral_created.append(client_obj)
        return client_obj

    app.dependency_overrides[get_settings] = lambda: _make_settings("supabase")
    client = TestClient(app)
    with (
        patch("app.routers.auth.get_supabase_client", return_value=fake_sb),
        patch(
            "app.routers.auth.get_ephemeral_public_supabase_client",
            side_effect=_new_ephemeral,
        ),
    ):
        yield client, store, users, fake_sb, ephemeral_created
    app.dependency_overrides.pop(get_settings, None)


def test_username_availability_case_insensitive_wildcard_and_no_email_leak(username_env) -> None:
    client, _store, _users, _sb, _eph = username_env

    taken = client.get("/api/auth/supabase/username-availability?username=shruthi")
    assert taken.status_code == 200
    body = taken.json()
    assert body["available"] is False
    assert body["message"] == "Username is not available"
    assert "email" not in body
    assert "user_id" not in body
    assert "shruthi.private@example.com" not in taken.text

    # Wildcard check: `axb` exists, so `a_b` MUST still be reported AVAILABLE!
    underscore_avail = client.get("/api/auth/supabase/username-availability?username=a_b")
    assert underscore_avail.status_code == 200
    assert underscore_avail.json()["available"] is True

    # Invalid username format rejected
    bad = client.get("/api/auth/supabase/username-availability?username=a!")
    assert bad.status_code == 422


def test_participant_signup_ephemeral_client_duplicate_and_rollback(username_env) -> None:
    client, store, users, fake_sb, ephemeral_created = username_env

    dup = client.post(
        "/api/auth/supabase/participant-signup",
        json={
            "full_name": "Another Shruthi",
            "username": "SHRUTHI",
            "email": "other@example.com",
            "password": "Password1",
        },
    )
    assert dup.status_code == 409
    assert "not available" in dup.json()["detail"].lower()

    # Underscore username `a_b` succeeds even though `axb` exists!
    ok = client.post(
        "/api/auth/supabase/participant-signup",
        json={
            "full_name": "A B",
            "username": "a_b",
            "email": "ab@example.com",
            "password": "Password1",
        },
    )
    assert ok.status_code == 201
    assert ok.json()["needsEmailConfirmation"] is True
    assert len(ephemeral_created) == 1
    assert any(r["username"] == "a_b" for r in store["participant_usernames"])

    # Simulate race-condition collision during username INSERT -> Auth user rolled back!
    with patch.object(
        auth_router.ParticipantUsernamesRepository,
        "create",
        side_effect=Exception("23505 duplicate key value violates unique constraint"),
    ):
        race = client.post(
            "/api/auth/supabase/participant-signup",
            json={
                "full_name": "Race User",
                "username": "race_user",
                "email": "race@example.com",
                "password": "Password1",
            },
        )
    assert race.status_code == 409
    assert len(fake_sb.auth.deleted_ids) == 1
    assert all(u["email"] != "race@example.com" for u in users.values())


def test_participant_username_login_security_and_concurrency(username_env) -> None:
    client, store, _users, _sb, ephemeral_created = username_env

    # Two concurrent logins each get their OWN ephemeral client and their OWN token
    def _do_login(uname: str, pw: str):
        return client.post(
            "/api/auth/supabase/participant-login",
            json={"username": uname, "password": pw},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_do_login, "sHrUtHi", "Password1")
        f2 = pool.submit(_do_login, "AXB", "Password2")
        r1, r2 = f1.result(), f2.result()

    assert r1.status_code == 200 and r1.json()["access_token"] == f"tok-{PART_ID}"
    assert r2.status_code == 200 and r2.json()["access_token"] == f"tok-{PART2_ID}"
    assert len(ephemeral_created) == 2

    # Unknown username & wrong password return IDENTICAL generic 401
    unknown = _do_login("does_not_exist", "Password1")
    wrong_pw = _do_login("shruthi", "WrongPassword9")
    assert unknown.status_code == 401 and wrong_pw.status_code == 401
    assert unknown.json()["detail"] == wrong_pw.json()["detail"] == "Invalid username or password."

    # Evaluator cannot authenticate via participant username login even if a row existed
    store["participant_usernames"].append({"user_id": EVAL_ID, "username": "eval_user"})
    eval_try = _do_login("eval_user", "Password1")
    assert eval_try.status_code == 401
    assert eval_try.json()["detail"] == "Invalid username or password."


def test_rate_limiting_on_signup_and_login(username_env) -> None:
    client, _store, _users, _sb, _eph = username_env
    auth_router._RATE_LIMIT_HITS.clear()

    # Login limit = 15/min/IP
    for _ in range(15):
        r = client.post(
            "/api/auth/supabase/participant-login",
            json={"username": "nobody", "password": "BadPassword1"},
        )
        assert r.status_code == 401
    assert (
        client.post(
            "/api/auth/supabase/participant-login",
            json={"username": "nobody", "password": "BadPassword1"},
        ).status_code
        == 429
    )

    # Signup limit = 10/min/IP
    for _ in range(10):
        r = client.post(
            "/api/auth/supabase/participant-signup",
            json={
                "full_name": "Dup",
                "username": "shruthi",
                "email": "d@example.com",
                "password": "Password1",
            },
        )
        assert r.status_code == 409
    assert (
        client.post(
            "/api/auth/supabase/participant-signup",
            json={
                "full_name": "Dup",
                "username": "shruthi",
                "email": "d@example.com",
                "password": "Password1",
            },
        ).status_code
        == 429
    )


def test_username_endpoints_return_503_in_legacy_mode() -> None:
    app.dependency_overrides[get_settings] = lambda: _make_settings("legacy")
    client = TestClient(app)
    try:
        assert (
            client.get("/api/auth/supabase/username-availability?username=abc").status_code
            == 503
        )
        assert (
            client.post(
                "/api/auth/supabase/participant-login",
                json={"username": "abc", "password": "Password1"},
            ).status_code
            == 503
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_signup_uses_implicit_flow_and_login_keeps_default_flow(username_env) -> None:
    client, _store, _users, _sb, _eph = username_env
    captured_kwargs: list[dict] = []

    def _spy_ephemeral(*args, **kwargs):
        captured_kwargs.append(dict(kwargs))
        return SimpleNamespace(auth=_FakeEphemeralPublicAuth(_users))

    with patch(
        "app.routers.auth.get_ephemeral_public_supabase_client",
        side_effect=_spy_ephemeral,
    ):
        signup = client.post(
            "/api/auth/supabase/participant-signup",
            json={
                "full_name": "Implicit User",
                "username": "implicit_user",
                "email": "implicit@example.com",
                "password": "Password1",
            },
        )
        assert signup.status_code == 201
        assert captured_kwargs[-1] == {"flow_type": "implicit"}

        login = client.post(
            "/api/auth/supabase/participant-login",
            json={"username": "shruthi", "password": "Password1"},
        )
        assert login.status_code == 200
        assert captured_kwargs[-1] == {}


def test_ephemeral_client_passes_flow_type_only_when_specified() -> None:
    from app.services import supabase_client as sc

    captured_options: list[object] = []

    def _fake_create_client(_url, _key, options=None):
        captured_options.append(options)
        return SimpleNamespace()

    with (
        patch("app.services.supabase_client.get_settings", return_value=_make_settings("supabase")),
        patch("app.services.supabase_client.create_client", side_effect=_fake_create_client),
    ):
        sc.get_ephemeral_public_supabase_client(flow_type="implicit")
        sc.get_ephemeral_public_supabase_client()

    assert captured_options[0].flow_type == "implicit"
    assert captured_options[0].persist_session is False
    assert captured_options[0].auto_refresh_token is False
    assert captured_options[1].flow_type == "pkce"
