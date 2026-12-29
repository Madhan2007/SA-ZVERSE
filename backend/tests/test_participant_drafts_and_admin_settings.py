from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import get_current_user
from app.core.config import Settings, get_settings
from app.main import app

PART_1 = "11111111-1111-1111-1111-111111111111"
PART_2 = "22222222-2222-2222-2222-222222222222"
ADMIN_1 = "aaaaaaaa-0000-0000-0000-000000000001"


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="test-secret-key-at-least-32-chars-long!!",
        auth_mode="supabase",
        supabase_url="https://fake-project.supabase.co",
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_publishable_key="fake-publishable-key-for-tests",
    )


class _MissingTableError(Exception):
    def __init__(self, table: str) -> None:
        super().__init__(f'relation "public.{table}" does not exist')
        self.code = "42P01"


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str, missing_tables: set[str]) -> None:
        self.store = store
        self.table = table
        self.missing_tables = missing_tables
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

    def delete(self):
        self._op = "delete"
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
            rv = str(row.get(col) or "")
            if op == "eq" and rv != str(val):
                return False
            if op == "ilike" and rv.lower() != str(val).lower():
                return False
        return True

    def execute(self):
        if self.table in self.missing_tables:
            raise _MissingTableError(self.table)
        rows = self.store.setdefault(self.table, [])
        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            row = dict(self._payload)
            row.setdefault("id", f"{self.table}-{len(rows) + 1}")
            rows.append(row)
            return SimpleNamespace(data=[dict(row)])
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        if self._op == "delete":
            kept = [r for r in rows if not self._matches(r)]
            self.store[self.table] = kept
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=[])


class _FakeDB:
    def __init__(self, missing_tables: set[str] | None = None) -> None:
        self.store: dict[str, list[dict]] = {"domains": [], "announcements": []}
        self.missing_tables = missing_tables or set()

    def table(self, name: str):
        return _FakeQuery(self.store, name, self.missing_tables)


def test_participant_draft_save_restore_isolate_delete() -> None:
    db = _FakeDB()
    app.dependency_overrides[get_settings] = _make_settings
    app.dependency_overrides[get_current_user] = lambda: {
        "id": PART_1,
        "role": "participant",
        "roles": ["participant"],
    }
    client = TestClient(app)
    try:
        with patch("app.routers.participant.get_supabase_client", return_value=db):
            # Save ignores client-supplied user_id and binds strictly to PART_1.
            saved = client.put(
                "/api/participant/registration-draft",
                json={
                    "user_id": PART_2,
                    "draft": {
                        "projectTitle": "AI Crop Agent",
                        "domain": "Agriculture",
                        "problemStatement": "Yield loss",
                        "secretAdminField": "should-be-stripped",
                    },
                },
            )
            assert saved.status_code == 200
            assert saved.json()["saved"] is True
            assert "secretAdminField" not in saved.json()["draft"]

            # Restore works for owner.
            restored = client.get("/api/participant/registration-draft")
            assert restored.status_code == 200
            assert restored.json()["draft"]["projectTitle"] == "AI Crop Agent"

            # Another participant cannot see PART_1's draft.
            app.dependency_overrides[get_current_user] = lambda: {
                "id": PART_2,
                "role": "participant",
                "roles": ["participant"],
            }
            other = client.get("/api/participant/registration-draft")
            assert other.status_code == 200
            assert other.json()["draft"] is None

            # Delete works for PART_1.
            app.dependency_overrides[get_current_user] = lambda: {
                "id": PART_1,
                "role": "participant",
                "roles": ["participant"],
            }
            assert client.delete("/api/participant/registration-draft").status_code == 200
            assert client.get("/api/participant/registration-draft").json()["draft"] is None
    finally:
        app.dependency_overrides.clear()


def test_participant_draft_returns_503_when_migration_026_unapplied() -> None:
    db = _FakeDB(missing_tables={"participant_registration_drafts"})
    app.dependency_overrides[get_settings] = _make_settings
    app.dependency_overrides[get_current_user] = lambda: {
        "id": PART_1,
        "role": "participant",
        "roles": ["participant"],
    }
    client = TestClient(app)
    try:
        with patch("app.routers.participant.get_supabase_client", return_value=db):
            res = client.put(
                "/api/participant/registration-draft",
                json={"draft": {"projectTitle": "Draft"}},
            )
            assert res.status_code == 503
            assert "temporarily unavailable" in res.json()["detail"].lower()
            assert ".sql" not in res.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_admin_domains_and_announcements_rbac_and_persistence() -> None:
    db = _FakeDB()
    app.dependency_overrides[get_settings] = _make_settings
    app.dependency_overrides[get_current_user] = lambda: {
        "id": PART_1,
        "role": "participant",
        "roles": ["participant"],
    }
    client = TestClient(app)
    try:
        with patch("app.routers.admin.get_supabase_client", return_value=db):
            assert client.post("/api/admin/domains", json={"name": "AI Safety"}).status_code == 403
            assert (
                client.post(
                    "/api/admin/announcements",
                    json={"title": "Notice", "message": "Hello"},
                ).status_code
                == 403
            )

            app.dependency_overrides[get_current_user] = lambda: {
                "id": ADMIN_1,
                "role": "admin",
                "roles": ["admin"],
            }
            d1 = client.post(
                "/api/admin/domains",
                json={"name": "AI Safety", "description": "Alignment and guardrails"},
            )
            assert d1.status_code == 201
            assert d1.json()["name"] == "AI Safety"

            # Duplicate domain rejected case-insensitively.
            dup = client.post("/api/admin/domains", json={"name": "ai safety"})
            assert dup.status_code == 409

            ann = client.post(
                "/api/admin/announcements",
                json={
                    "title": "Submissions closing soon",
                    "message": "Submit before 6 PM IST.",
                    "targetAudience": "participants",
                    "status": "published",
                },
            )
            assert ann.status_code == 201
            assert ann.json()["status"] == "published"
            assert db.store["announcements"][0]["created_by"] == ADMIN_1
    finally:
        app.dependency_overrides.clear()
