"""
Offline tests for the three Supabase-mode participant registration endpoints:
- GET /api/participant/domains
- POST /api/participant/registration
- POST /api/participant/teams/{team_id}/members

Uses strictly in-memory fake Supabase tables and ephemeral HS256 JWTs.
Zero live Supabase connections, zero SQL execution, zero secret exposure.
"""

from __future__ import annotations

import json
import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.services.drive_service import GoogleDrivePlaybackService

FAKE_SUPABASE_URL = "https://mock-reg.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SB_JWT_SECRET = "supabase-reg-test-hs256-secret-32chars-minimum!"

LEADER_ID = "11111111-1111-1111-1111-111111111111"
MEMBER_ID = "22222222-2222-2222-2222-222222222222"
THIRD_ID = "33333333-3333-3333-3333-333333333333"
EVAL_ID = "44444444-4444-4444-4444-444444444444"
ADMIN_ID = "55555555-5555-5555-5555-555555555555"
OTHER_TEAM_LEADER_ID = "66666666-6666-6666-6666-666666666666"

ACTIVE_DOMAIN_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
ACTIVE_DOMAIN_2_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2"
INACTIVE_DOMAIN_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa9"
HACKATHON_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_jwt_audience="authenticated",
        supabase_jwt_secret=FAKE_SB_JWT_SECRET,
        google_oauth_client_id="",
        google_oauth_client_secret="",
        google_oauth_refresh_token="",
        google_drive_organizer_folder_id="",
    )


def _token(user_id: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": user_id,
            "email": email,
            "iss": FAKE_ISSUER,
            "aud": "authenticated",
            "iat": now,
            "exp": now + 3600,
        },
        FAKE_SB_JWT_SECRET,
        algorithm="HS256",
    )


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _FakeAdminAuth:
    def __init__(self, users: list[dict[str, object]]) -> None:
        self._users = users

    def list_users(self, page: int | None = None, per_page: int | None = None):
        size = per_page or 50
        p = page or 1
        start = (p - 1) * size
        end = start + size
        return [
            SimpleNamespace(
                id=u["id"],
                email=u["email"],
                email_confirmed_at=u.get("email_confirmed_at", "2026-01-01T00:00:00Z"),
            )
            for u in self._users[start:end]
        ]


class _FakeQuery:
    def __init__(
        self,
        store: dict[str, list[dict]],
        table_name: str,
        *,
        fail_insert_table: str | None = None,
    ) -> None:
        self.store = store
        self.table_name = table_name
        self._fail_insert_table = fail_insert_table
        self._filters: list[tuple[str, object]] = []
        self._order_col: str | None = None
        self._range: tuple[int, int] | None = None
        self._limit: int | None = None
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

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, col: str, *_args, **_kwargs):
        self._order_col = col
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def execute(self):
        rows = self.store.setdefault(self.table_name, [])
        if self._op == "insert":
            if self._fail_insert_table == self.table_name:
                raise RuntimeError("simulated database failure")
            row = {"id": self._payload.get("id") or str(uuid.uuid4()), **self._payload}
            rows.append(row)
            return SimpleNamespace(data=[dict(row)])

        matched = [
            r
            for r in rows
            if all(
                r.get(c) is val if isinstance(val, bool) else str(r.get(c)) == str(val)
                for c, val in self._filters
            )
        ]
        if self._op == "update":
            for r in matched:
                r.update(self._payload or {})
            return SimpleNamespace(data=[dict(r) for r in matched])
        if self._op == "delete":
            self.store[self.table_name] = [r for r in rows if r not in matched]
            return SimpleNamespace(data=[dict(r) for r in matched])

        if self._order_col:
            matched.sort(key=lambda r: str(r.get(self._order_col) or ""))
        if self._range is not None:
            start, end = self._range
            matched = matched[start : end + 1]
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=[dict(r) for r in matched])


class _FakeSupabase:
    def __init__(self, store: dict[str, list[dict]], auth_users: list[dict[str, str]]) -> None:
        self.store = store
        self.auth = SimpleNamespace(admin=_FakeAdminAuth(auth_users))
        self.fail_insert_table: str | None = None

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(
            self.store,
            name,
            fail_insert_table=self.fail_insert_table,
        )


def _base_store() -> tuple[dict[str, list[dict]], list[dict[str, str]]]:
    auth_users = [
        {"id": LEADER_ID, "email": "leader@sazverse.dev"},
        {"id": MEMBER_ID, "email": "member2@sazverse.dev"},
        {"id": THIRD_ID, "email": "member3@sazverse.dev"},
        {"id": EVAL_ID, "email": "evaluator@sazverse.dev"},
        {"id": ADMIN_ID, "email": "admin@sazverse.dev"},
        {"id": OTHER_TEAM_LEADER_ID, "email": "other@sazverse.dev"},
    ]
    store: dict[str, list[dict]] = {
        "domains": [
            {
                "id": ACTIVE_DOMAIN_ID,
                "name": "Healthcare & Life Sciences",
                "description": "Clinical AI agents.",
                "is_active": True,
                "created_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": ACTIVE_DOMAIN_2_ID,
                "name": "Cybersecurity & Digital Safety",
                "description": "Threat detection AI.",
                "is_active": True,
                "created_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": INACTIVE_DOMAIN_ID,
                "name": "Deprecated Track",
                "description": "Should never be returned.",
                "is_active": False,
                "created_at": "2026-01-01T00:00:00Z",
            },
        ],
        "hackathons": [
            {
                "id": HACKATHON_ID,
                "hackathon_name": "SA-ZVERSE-AI",
                "description": "Main event",
                "max_team_size": 2,
                "status": "registration_open",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        ],
        "evaluators": [
            {
                "id": "eeee0000-0000-0000-0000-000000000001",
                "profile_id": EVAL_ID,
                "designation": "Lead Evaluator (L1 & L2)",
                "organization": "SAEC",
                "created_at": "2026-01-01T00:00:00Z",
            }
        ],
        "profiles": [
            {"id": LEADER_ID, "full_name": "Leader One", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"},
            {"id": MEMBER_ID, "full_name": "Member Two", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"},
            {"id": THIRD_ID, "full_name": "Member Three", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"},
            {"id": EVAL_ID, "full_name": "Evaluator One", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"},
            {"id": ADMIN_ID, "full_name": "Admin One", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"},
            {"id": OTHER_TEAM_LEADER_ID, "full_name": "Other Leader", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"},
        ],
        "user_roles": [
            {"user_id": LEADER_ID, "role": "participant"},
            {"user_id": MEMBER_ID, "role": "participant"},
            {"user_id": THIRD_ID, "role": "participant"},
            {"user_id": EVAL_ID, "role": "evaluator"},
            {"user_id": ADMIN_ID, "role": "admin"},
            {"user_id": OTHER_TEAM_LEADER_ID, "role": "participant"},
        ],
        "participants": [],
        "participant_registrations": [],
        "teams": [],
        "team_members": [],
        "projects": [],
        "project_submissions": [],
        "project_documents": [],
        "project_links": [],
        "evaluator_assignments": [],
        "evaluations": [],
        "evaluation_correction_requests": [],
        "notifications": [],
    }
    return store, auth_users


@pytest.fixture
def env(tmp_path):
    store, auth_users = _base_store()
    fake_sb = _FakeSupabase(store, auth_users)
    settings = _make_settings()
    settings.upload_dir = str(tmp_path / "uploads")
    app.dependency_overrides[get_settings] = lambda: settings
    with (
        patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.participant.get_supabase_client", return_value=fake_sb),
        patch(
            "app.routers.participant.drive_playback_service",
            GoogleDrivePlaybackService(settings),
        ),
    ):
        yield TestClient(app), store, fake_sb, settings
    app.dependency_overrides.clear()


def _sample_payload(
    *,
    domain: str = ACTIVE_DOMAIN_ID,
    team_size: int = 1,
    members: list[dict[str, str]] | None = None,
    demo_video_url: str | None = "https://drive.google.com/file/d/1DemoVidAbCdEfGhIj12/view",
    team_name: str = "Vector Agents",
    project_title: str = "Clinical Triage Agent",
    problem_statement: str = "Hospitals need faster triage workflows.",
) -> dict:
    return {
        "team": {
            "teamName": team_name,
            "teamSize": team_size,
            "collegeName": "SA Engineering College",
            "department": "CSE-AIML",
            "leaderName": "Leader One",
            "leaderEmail": "leader@sazverse.dev",
            "leaderPhone": "9876543210",
            "members": members or [],
        },
        "project": {
            "projectTitle": project_title,
            "domain": domain,
            "problemStatement": problem_statement,
            "objectives": "Reduce triage wait times safely.",
            "technologies": "FastAPI, React, Supabase",
            "githubUrl": "https://github.com/sazverse/triage-agent",
            "demoVideoUrl": demo_video_url,
            "architectureImage": [
                {"name": "arch.png", "url": "https://example.com/arch.png"}
            ],
            "documentation": [
                {"name": "report.pdf", "url": "https://example.com/report.pdf"}
            ],
            "supportingFiles": [
                {"name": "deck.pptx", "url": "https://example.com/deck.pptx"}
            ],
        },
    }


def test_domains_returns_only_active_domains_and_matches_frontend_shape(env) -> None:
    client, store, fake_sb, _ = env
    resp = client.get("/api/participant/domains")
    assert resp.status_code == 200
    domains = resp.json()["domains"]
    assert [d["id"] for d in domains] == [ACTIVE_DOMAIN_2_ID, ACTIVE_DOMAIN_ID]
    assert all(d["id"] != INACTIVE_DOMAIN_ID for d in domains)
    for d in domains:
        assert set(d.keys()) == {"id", "value", "label", "name", "description"}
        assert d["value"] == d["id"]
        assert d["label"] == d["name"]

    # Database error returns safe 503 without leaking details
    def _boom(_name: str):
        raise RuntimeError("secret connection string leaked")

    fake_sb.table = _boom  # type: ignore[assignment]
    err_resp = client.get("/api/participant/domains")
    assert err_resp.status_code == 503
    assert "secret" not in err_resp.text.lower()


def test_registration_multipart_duo_success_and_dashboard_readback(env) -> None:
    client, store, _, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))
    payload = _sample_payload(
        team_size=2,
        members=[
            {"name": "Member Two", "email": "member2@sazverse.dev", "phone": "9123456789"}
        ],
    )
    resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        data={"registration": json.dumps(payload)},
    )
    assert resp.status_code == 201
    body = resp.json()
    team_id = body["teamId"]
    assert body["team_id"] == team_id
    assert body["team_size"] == 2
    assert body["teamSize"] == "2"
    assert body["domain_id"] == ACTIVE_DOMAIN_ID
    assert body["hackathon_id"] == HACKATHON_ID
    assert body["drive_file_id"] == "1DemoVidAbCdEfGhIj12"
    assert body["stage_status"] == "submitted"

    assert len(store["teams"]) == 1
    assert len(store["participants"]) == 2
    assert len(store["participant_registrations"]) == 2
    assert len(store["team_members"]) == 2
    assert {m["member_role"] for m in store["team_members"]} == {"leader", "member"}

    project = store["projects"][0]
    assert project["domain_id"] == ACTIVE_DOMAIN_ID
    assert project["hackathon_id"] == HACKATHON_ID
    assert project["objectives"] == "Reduce triage wait times safely."
    assert project["tech_stack"] == ["FastAPI", "React", "Supabase"]

    submission = store["project_submissions"][0]
    assert submission["video_file_id"] == "1DemoVidAbCdEfGhIj12"
    assert submission["source_video_url"] == "https://drive.google.com/file/d/1DemoVidAbCdEfGhIj12/view"
    assert submission["copy_status"] == "submitted"
    assert submission["submission_status"] == "submitted"

    assert {l["link_type"] for l in store["project_links"]} == {"github", "demo"}
    assert {d["document_type"] for d in store["project_documents"]} == {"report", "other", "ppt"}

    # Dashboard loads registered team & project cleanly
    dash = client.get("/api/participant/dashboard", headers=leader_hdr)
    assert dash.status_code == 200
    assert dash.json()["teamId"] == team_id
    assert dash.json()["team"]["teamSize"] == "2"


def test_registration_validation_domain_auth_duplicates_and_rollback(env) -> None:
    client, store, fake_sb, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))
    eval_hdr = _hdr(_token(EVAL_ID, "evaluator@sazverse.dev"))

    # Unauthenticated & wrong role
    assert client.post("/api/participant/registration", json=_sample_payload()).status_code == 401
    assert (
        client.post(
            "/api/participant/registration", headers=eval_hdr, json=_sample_payload()
        ).status_code
        == 403
    )

    # Inactive or nonexistent domain -> 422
    assert (
        client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(domain=INACTIVE_DOMAIN_ID),
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(domain="Nonexistent Domain"),
        ).status_code
        == 422
    )

    # Blank required field -> 422
    assert (
        client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(team_name="   "),
        ).status_code
        == 422
    )

    # Team size > 2 -> 422
    assert (
        client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(
                team_size=3,
                members=[
                    {"name": "M2", "email": "member2@sazverse.dev", "phone": "1"},
                    {"name": "M3", "email": "member3@sazverse.dev", "phone": "2"},
                ],
            ),
        ).status_code
        == 422
    )

    # Unregistered member email -> 422 and zero orphan rows
    assert (
        client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(
                team_size=2,
                members=[{"name": "Ghost", "email": "ghost@sazverse.dev", "phone": "123"}],
            ),
        ).status_code
        == 422
    )
    assert store["teams"] == []

    # Non-participant (evaluator) as team member -> 422
    assert (
        client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(
                team_size=2,
                members=[{"name": "Eval", "email": "evaluator@sazverse.dev", "phone": "123"}],
            ),
        ).status_code
        == 422
    )
    assert store["teams"] == []

    # DB failure during projects insert rolls back teams, team_members, participants, registrations
    fake_sb.fail_insert_table = "projects"
    fail_resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        json=_sample_payload(domain="Healthcare & Life Sciences"),
    )
    assert fail_resp.status_code == 500
    assert "simulated database failure" not in fail_resp.text.lower()
    assert store["teams"] == []
    assert store["team_members"] == []
    assert store["participants"] == []
    assert store["participant_registrations"] == []
    fake_sb.fail_insert_table = None

    # Valid solo registration by domain name succeeds (201)
    ok_resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        json=_sample_payload(domain="Cybersecurity & Digital Safety"),
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["domain_id"] == ACTIVE_DOMAIN_2_ID

    # Duplicate registration by same leader -> 409
    dup_resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        json=_sample_payload(team_name="Second Team"),
    )
    assert dup_resp.status_code == 409
    assert len(store["teams"]) == 1


def test_add_team_member_enforces_ownership_identity_duplicates_limit_and_lock(env) -> None:
    client, store, fake_sb, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))
    other_hdr = _hdr(_token(OTHER_TEAM_LEADER_ID, "other@sazverse.dev"))
    eval_hdr = _hdr(_token(EVAL_ID, "evaluator@sazverse.dev"))
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))

    reg = client.post("/api/participant/registration", headers=leader_hdr, json=_sample_payload())
    assert reg.status_code == 201
    team_id = reg.json()["teamId"]
    project_id = reg.json()["project_id"]

    # Register another solo team so we can test cross-team duplicate membership
    other_reg = client.post(
        "/api/participant/registration",
        headers=other_hdr,
        json=_sample_payload(team_name="Other Team"),
    )
    assert other_reg.status_code == 201

    member_url = f"/api/participant/teams/{team_id}/members"
    member2_body = {"name": "Member Two", "email": "member2@sazverse.dev", "phone": "9000000002"}

    # Unauthenticated -> 401; wrong role / non-owner -> 403; invalid UUID -> 404
    assert client.post(member_url, json=member2_body).status_code == 401
    assert client.post(member_url, headers=eval_hdr, json=member2_body).status_code == 403
    assert client.post(member_url, headers=other_hdr, json=member2_body).status_code == 403
    assert (
        client.post(
            "/api/participant/teams/not-a-uuid/members", headers=leader_hdr, json=member2_body
        ).status_code
        == 404
    )

    # Unregistered email / evaluator account -> 422
    assert (
        client.post(
            member_url,
            headers=leader_hdr,
            json={"name": "Ghost", "email": "ghost@sazverse.dev", "phone": "1"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            member_url,
            headers=leader_hdr,
            json={"name": "Eval", "email": "evaluator@sazverse.dev", "phone": "1"},
        ).status_code
        == 422
    )

    # Suspended/inactive member -> 403
    member_profile = next(p for p in store["profiles"] if p["id"] == MEMBER_ID)
    member_profile["account_status"] = "inactive"
    assert client.post(member_url, headers=leader_hdr, json=member2_body).status_code == 403
    member_profile["account_status"] = "active"

    # Self-add (leader) -> 409; member already in another team -> 409
    assert (
        client.post(
            member_url,
            headers=leader_hdr,
            json={"name": "Leader One", "email": "leader@sazverse.dev", "phone": "1"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            member_url,
            headers=leader_hdr,
            json={"name": "Other", "email": "other@sazverse.dev", "phone": "1"},
        ).status_code
        == 409
    )

    # Valid add succeeds (201) and brings team size to 2
    added = client.post(member_url, headers=leader_hdr, json=member2_body)
    assert added.status_code == 201
    assert added.json()["teamSize"] == "2"
    assert added.json()["member"]["memberRole"] == "member"
    assert len([m for m in store["team_members"] if m["team_id"] == team_id]) == 2

    # Adding duplicate or 3rd member fails with 409 (even for admin)
    assert client.post(member_url, headers=leader_hdr, json=member2_body).status_code == 409
    assert (
        client.post(
            member_url,
            headers=admin_hdr,
            json={"name": "Third", "email": "member3@sazverse.dev", "phone": "3"},
        ).status_code
        == 409
    )

    # Evaluation lock prevents member changes even if team is solo
    other_team_id = other_reg.json()["teamId"]
    other_project_id = other_reg.json()["project_id"]
    existing_l1 = next(
        a
        for a in store["evaluator_assignments"]
        if a["project_id"] == other_project_id and a["evaluation_level"] == "L1"
    )
    assign_id = existing_l1["id"]
    store["evaluations"].append(
        {"id": str(uuid.uuid4()), "assignment_id": assign_id, "rubric_version_id": "r-1", "evaluation_status": "finalized"}
    )
    assert (
        client.post(
            f"/api/participant/teams/{other_team_id}/members",
            headers=other_hdr,
            json={"name": "Third", "email": "member3@sazverse.dev", "phone": "3"},
        ).status_code
        == 409
    )
    # Also verify admin can successfully add a valid 2nd participant to a solo team
    fourth_id = "77777777-7777-7777-7777-777777777777"
    store["profiles"].append(
        {"id": fourth_id, "full_name": "Member Four", "account_status": "active", "accepted_terms": True, "accepted_at": "2026-01-01T00:00:00Z"}
    )
    store["user_roles"].append({"user_id": fourth_id, "role": "participant"})
    third_hdr = _hdr(_token(THIRD_ID, "member3@sazverse.dev"))
    third_reg = client.post(
        "/api/participant/registration",
        headers=third_hdr,
        json=_sample_payload(team_name="Third Solo"),
    )
    assert third_reg.status_code == 201
    third_team_id = third_reg.json()["teamId"]
    assert project_id != third_reg.json()["project_id"]
    with patch.object(
        fake_sb.auth.admin,
        "list_users",
        return_value=[
            SimpleNamespace(
                id=fourth_id,
                email="member4@sazverse.dev",
                email_confirmed_at="2026-01-01T00:00:00Z",
            )
        ],
    ):
        admin_add = client.post(
            f"/api/participant/teams/{third_team_id}/members",
            headers=admin_hdr,
            json={"name": "Member Four", "email": "member4@sazverse.dev", "phone": "9000000004"},
        )
    assert admin_add.status_code == 201
    assert admin_add.json()["teamSize"] == "2"

    # Consistency: add_member_by_email creates a participant_registrations row too
    member_part = next(p for p in store["participants"] if p["profile_id"] == MEMBER_ID)
    assert any(
        r["participant_id"] == member_part["id"] and r["status"] == "confirmed"
        for r in store["participant_registrations"]
    )
    fourth_part = next(p for p in store["participants"] if p["profile_id"] == fourth_id)
    assert any(
        r["participant_id"] == fourth_part["id"] and r["status"] == "confirmed"
        for r in store["participant_registrations"]
    )


def test_upload_cleanup_and_size_limits_preserve_existing_files(env) -> None:
    client, store, fake_sb, settings = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))
    upload_dir = settings.upload_path
    existing_file = upload_dir / "local-existing001_keep.pdf"
    existing_file.write_bytes(b"existing-project-file")

    # 1. Invalid domain rejects BEFORE writing uploads to disk
    bad_domain_resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        data={"registration": json.dumps(_sample_payload(domain=INACTIVE_DOMAIN_ID))},
        files={"documentation": ("doc.pdf", b"%PDF-1.4 sample", "application/pdf")},
    )
    assert bad_domain_resp.status_code == 422
    assert list(upload_dir.iterdir()) == [existing_file]

    # 2. DB failure after persisting files deletes ONLY the new request's uploads
    observed_cleanup_count = 0
    from app.routers import participant as participant_router

    orig_cleanup = participant_router._cleanup_created_upload_files

    def _spy_cleanup(paths, root):
        nonlocal observed_cleanup_count
        observed_cleanup_count = len(paths)
        return orig_cleanup(paths, root)

    fake_sb.fail_insert_table = "projects"
    with patch("app.routers.participant._cleanup_created_upload_files", side_effect=_spy_cleanup):
        fail_resp = client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            data={"registration": json.dumps(_sample_payload(demo_video_url=None))},
            files={
                "architecture_image": ("arch.png", b"\x89PNG\r\n\x1a\narch", "image/png"),
                "documentation": ("report.pdf", b"%PDF-1.4 doc", "application/pdf"),
                "demo_video": ("demo.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4"),
            },
        )
    assert fail_resp.status_code == 500
    assert observed_cleanup_count == 3
    assert list(upload_dir.iterdir()) == [existing_file]
    assert existing_file.read_bytes() == b"existing-project-file"
    fake_sb.fail_insert_table = None

    # 3. Oversized document upload returns 413 and leaves no orphan file
    from app.routers.participant import MAX_DOCUMENT_UPLOAD_BYTES

    oversized_resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        data={"registration": json.dumps(_sample_payload())},
        files={
            "documentation": (
                "huge.pdf",
                b"x" * (MAX_DOCUMENT_UPLOAD_BYTES + 1),
                "application/pdf",
            )
        },
    )
    assert oversized_resp.status_code == 413
    assert list(upload_dir.iterdir()) == [existing_file]

    # 4. demo_video file is skipped when demo_video_url is supplied (no wasted file on disk)
    ok_resp = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        data={"registration": json.dumps(_sample_payload())},
        files={
            "demo_video": ("unused.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4"),
            "documentation": ("report.pdf", b"%PDF-1.4 ok", "application/pdf"),
        },
    )
    assert ok_resp.status_code == 201
    remaining = sorted(p.name for p in upload_dir.iterdir())
    assert len(remaining) == 2
    assert existing_file.name in remaining
    assert all("unused.mp4" not in name for name in remaining)


def test_hackathon_status_and_registration_date_boundaries(env) -> None:
    client, store, _, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))

    # Draft hackathon MUST NOT accept registrations (409)
    store["hackathons"][0]["status"] = "draft"
    assert (
        client.post(
            "/api/participant/registration", headers=leader_hdr, json=_sample_payload()
        ).status_code
        == 409
    )

    # Closed hackathon -> 409
    store["hackathons"][0]["status"] = "registration_closed"
    assert (
        client.post(
            "/api/participant/registration", headers=leader_hdr, json=_sample_payload()
        ).status_code
        == 409
    )

    # registration_open with future registration_start -> 409
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    store["hackathons"][0]["status"] = "registration_open"
    store["hackathons"][0]["registration_start"] = (now + timedelta(hours=2)).isoformat()
    store["hackathons"][0]["registration_end"] = (now + timedelta(days=2)).isoformat()
    not_open = client.post(
        "/api/participant/registration", headers=leader_hdr, json=_sample_payload()
    )
    assert not_open.status_code == 409
    assert "not opened" in not_open.json()["detail"].lower()

    # registration_open with past registration_end -> 409
    store["hackathons"][0]["registration_start"] = (now - timedelta(days=2)).isoformat()
    store["hackathons"][0]["registration_end"] = (now - timedelta(minutes=1)).isoformat()
    closed = client.post(
        "/api/participant/registration", headers=leader_hdr, json=_sample_payload()
    )
    assert closed.status_code == 409
    assert "closed" in closed.json()["detail"].lower()

    # registration_open within valid window -> 201
    store["hackathons"][0]["registration_start"] = (now - timedelta(minutes=5)).isoformat()
    store["hackathons"][0]["registration_end"] = (now + timedelta(hours=1)).isoformat()
    opened = client.post(
        "/api/participant/registration", headers=leader_hdr, json=_sample_payload()
    )
    assert opened.status_code == 201


def test_add_member_and_invitation_accept_respect_registration_closure(env) -> None:
    from datetime import datetime, timedelta, timezone

    client, store, _, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))
    member_hdr = _hdr(_token(MEMBER_ID, "member2@sazverse.dev"))
    now = datetime.now(timezone.utc)

    # Register a solo team while registration is open and inside configured dates
    store["hackathons"][0]["status"] = "registration_open"
    store["hackathons"][0]["registration_start"] = (now - timedelta(minutes=10)).isoformat()
    store["hackathons"][0]["registration_end"] = (now + timedelta(hours=2)).isoformat()

    reg = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        json=_sample_payload(team_size="1", members=[]),
    )
    assert reg.status_code == 201
    team_id = reg.json()["teamId"]

    # Seed a pending invitation for MEMBER_ID to join the solo team
    member_part_id = str(uuid.uuid4())
    store["participants"].append({"id": member_part_id, "profile_id": MEMBER_ID, "phone": "9000000002"})
    inv_id = str(uuid.uuid4())
    store.setdefault("team_invitations", []).append(
        {
            "id": inv_id,
            "team_id": team_id,
            "participant_id": member_part_id,
            "status": "pending",
            "created_at": now.isoformat(),
        }
    )

    member_payload = {"name": "Member Two", "email": "member2@sazverse.dev", "phone": "9876543211"}
    teams_before = [dict(t) for t in store["teams"]]
    projects_before = [dict(p) for p in store["projects"]]

    # Close registration -> all registration & membership mutations blocked with HTTP 409
    store["hackathons"][0]["status"] = "registration_closed"
    assert (
        client.post(
            f"/api/participant/teams/{team_id}/members",
            headers=leader_hdr,
            json=member_payload,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/participant/invitations/{inv_id}/accept",
            headers=member_hdr,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/participant/teams/{team_id}/join",
            headers=member_hdr,
            json={"invitation_id": inv_id},
        ).status_code
        == 409
    )
    assert store["teams"] == teams_before
    assert store["projects"] == projects_before
    assert len(store["team_members"]) == 1

    # Draft status -> adding member blocked (409)
    store["hackathons"][0]["status"] = "draft"
    assert (
        client.post(
            f"/api/participant/teams/{team_id}/members",
            headers=leader_hdr,
            json=member_payload,
        ).status_code
        == 409
    )

    # Open status but outside configured dates -> adding member blocked (409)
    store["hackathons"][0]["status"] = "registration_open"
    store["hackathons"][0]["registration_start"] = (now + timedelta(hours=1)).isoformat()
    assert (
        client.post(
            f"/api/participant/teams/{team_id}/members",
            headers=leader_hdr,
            json=member_payload,
        ).status_code
        == 409
    )
    store["hackathons"][0]["registration_start"] = (now - timedelta(hours=2)).isoformat()
    store["hackathons"][0]["registration_end"] = (now - timedelta(minutes=1)).isoformat()
    assert (
        client.post(
            f"/api/participant/teams/{team_id}/members",
            headers=leader_hdr,
            json=member_payload,
        ).status_code
        == 409
    )

    # Re-open within valid date window -> adding member succeeds (201)
    store["hackathons"][0]["registration_end"] = (now + timedelta(hours=1)).isoformat()
    add_ok = client.post(
        f"/api/participant/teams/{team_id}/members",
        headers=leader_hdr,
        json=member_payload,
    )
    assert add_ok.status_code == 201
    assert add_ok.json()["team_size"] == 2


def test_registration_consistency_phone_restore_email_confirm_and_rollback_logging(env, caplog) -> None:
    client, store, fake_sb, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))

    # Pre-existing leader participant with original phone number
    leader_part_id = str(uuid.uuid4())
    store["participants"].append(
        {"id": leader_part_id, "profile_id": LEADER_ID, "phone": "1111111111"}
    )

    # 1. Unconfirmed member email MUST be rejected (422)
    with patch.object(
        fake_sb.auth.admin,
        "list_users",
        return_value=[
            SimpleNamespace(
                id=MEMBER_ID,
                email="member2@sazverse.dev",
                email_confirmed_at=None,
            )
        ],
    ):
        unconf_resp = client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(
                team_size=2,
                members=[{"name": "M2", "email": "member2@sazverse.dev", "phone": "999"}],
            ),
        )
    assert unconf_resp.status_code == 422
    assert "verify" in unconf_resp.json()["detail"].lower()
    assert store["participants"][0]["phone"] == "1111111111"

    # 2. Failed registration after updating leader phone restores previous phone AND logs rollback failure
    orig_table = fake_sb.table

    def _failing_table(name: str):
        q = orig_table(name)
        if name == "teams":
            orig_exec = q.execute

            def _exec_with_delete_fail():
                if q._op == "delete":
                    raise RuntimeError("simulated rollback delete failure")
                return orig_exec()

            q.execute = _exec_with_delete_fail  # type: ignore[method-assign]
        return q

    fake_sb.table = _failing_table  # type: ignore[assignment]
    fake_sb.fail_insert_table = "projects"
    with caplog.at_level("ERROR"):
        fail_resp = client.post(
            "/api/participant/registration",
            headers=leader_hdr,
            json=_sample_payload(),
        )
    assert fail_resp.status_code == 500
    assert store["participants"][0]["phone"] == "1111111111"
    assert any("Failed to rollback teams row" in rec.message for rec in caplog.records)
    fake_sb.fail_insert_table = None
    fake_sb.table = orig_table  # type: ignore[assignment]


def test_dashboard_round_trip_restores_all_persisted_fields_and_statuses(env) -> None:
    client, store, fake_sb, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))
    reg = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        json=_sample_payload(domain=ACTIVE_DOMAIN_ID),
    )
    assert reg.status_code == 201
    project_id = reg.json()["project_id"]

    # Simulate persisted organizer copy + Drive folder metadata + submitted ranking
    sub = store["project_submissions"][0]
    sub.update(
        {
            "source_video_url": "https://drive.google.com/file/d/1DemoVidAbCdEfGhIj12/view",
            "copied_file_id": "1CopiedOrgFileId999",
            "copied_file_url": "https://drive.google.com/file/d/1CopiedOrgFileId999/view",
            "copied_file_name": "demo_vec_1DemoVid.mp4",
            "copied_at": "2026-12-26T10:00:00+00:00",
            "copy_status": "copied",
            "drive_folder_id": "1FolderIdXYZ12345",
            "drive_folder_url": "https://drive.google.com/drive/folders/1FolderIdXYZ12345",
            "drive_folder_name": "VectorAgents_Leader_CSE",
            "drive_folder_checklist": {"demoVideo": True},
            "drive_folder_verified_at": "2026-12-26T09:00:00+00:00",
        }
    )
    store.setdefault("rankings", []).append(
        {
            "id": str(uuid.uuid4()),
            "hackathon_id": HACKATHON_ID,
            "project_id": project_id,
            "evaluation_id": str(uuid.uuid4()),
            "rank_position": 1,
            "total_score": 91.5,
            "submitted_to_admin": True,
        }
    )

    dash = client.get("/api/participant/dashboard", headers=leader_hdr)
    assert dash.status_code == 200
    body = dash.json()
    assert body["demoVideoCopiedToOrganizer"] is True
    assert body["demoVideoAccessVerified"] is True
    assert body["demoVideoSubmissionStatus"] == "copied"
    assert body["statuses"]["level2Ranking"] == "completed"

    proj = body["project"]
    assert proj["objectives"] == "Reduce triage wait times safely."
    assert proj["domain"] == "Healthcare & Life Sciences"
    assert proj["domainId"] == ACTIVE_DOMAIN_ID
    assert proj["sourceVideoUrl"] == "https://drive.google.com/file/d/1DemoVidAbCdEfGhIj12/view"
    assert proj["copiedFileUrl"] == "https://drive.google.com/file/d/1CopiedOrgFileId999/view"
    assert proj["copiedToOrganizer"] is True
    assert proj["copyStatus"] == "copied"
    assert proj["demoVideo"]["accessVerified"] is True
    assert proj["driveFolderId"] == "1FolderIdXYZ12345"
    assert proj["driveFolderUrl"] == "https://drive.google.com/drive/folders/1FolderIdXYZ12345"
    assert proj["driveFolder"]["folderName"] == "VectorAgents_Leader_CSE"
    assert [a["name"] for a in proj["architectureImage"]] == ["arch.png"]
    assert [d["name"] for d in proj["documentation"]] == ["report.pdf"]
    assert [s["name"] for s in proj["supportingFiles"]] == ["deck.pptx"]


def test_final_project_submit_validation_persistence_and_duplicate_guard(env) -> None:
    client, store, fake_sb, _ = env
    leader_hdr = _hdr(_token(LEADER_ID, "leader@sazverse.dev"))

    # Unauthenticated request rejected
    assert client.post("/api/participant/submit").status_code == 401

    reg = client.post(
        "/api/participant/registration",
        headers=leader_hdr,
        json=_sample_payload(domain=ACTIVE_DOMAIN_ID),
    )
    assert reg.status_code == 201
    team_id = reg.json()["teamId"]

    # Force draft state with an invalid link and missing objectives -> blocked (422)
    sub = store["project_submissions"][0]
    sub["submission_status"] = "draft"
    sub["submitted_at"] = None
    sub["source_video_url"] = "https://drive.google.com/drive/folders/1234567890"
    sub["copy_status"] = "none"
    sub["copied_file_id"] = None
    proj = store["projects"][0]
    orig_objectives = proj["objectives"]
    proj["objectives"] = ""

    blocked = client.post("/api/participant/submit", headers=leader_hdr, json={"team_id": team_id})
    assert blocked.status_code == 422
    missing = blocked.json()["detail"]["missingFields"]
    assert "Objectives" in missing
    assert "Demo video URL" in missing
    assert sub["submission_status"] == "draft"
    assert sub["submitted_at"] is None

    # Restore required fields with a valid direct link and no organizer copy -> submit succeeds (200)
    proj["objectives"] = orig_objectives
    sub["source_video_url"] = "https://drive.google.com/file/d/1DemoVidAbCdEfGhIj12/view"
    assert sub["copied_file_id"] is None

    ok = client.post("/api/participant/submit", headers=leader_hdr, json={"team_id": team_id})
    assert ok.status_code == 200
    body = ok.json()
    assert body["submissionStatus"] == "submitted"
    assert body["submittedAt"]
    assert sub["submission_status"] == "submitted"
    assert sub["submitted_at"] == body["submittedAt"]

    # Dashboard reflects submitted status
    dash = client.get("/api/participant/dashboard", headers=leader_hdr)
    assert dash.status_code == 200
    assert dash.json()["statuses"]["projectSubmission"] == "completed"

    # Duplicate submit blocked with 409
    dup = client.post("/api/participant/submit", headers=leader_hdr, json={"team_id": team_id})
    assert dup.status_code == 409
