"""
Offline tests verifying `AUTH_MODE=supabase` cutover behavior across ALL
routers (`auth`, `participant`, `evaluator`, `admin`) and confirmed-only
`TeammateDatabase.get_confirmed_overview()` pagination + team-size integrity checks.

Zero live Supabase connections, zero SQL execution, zero secret exposure.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.services.drive_service import GoogleDrivePlaybackService

ADMIN_ID = "55555555-5555-5555-5555-555555555555"
EVAL_ID = "44444444-4444-4444-4444-444444444444"
EVAL_RECORD_ID = "66666666-6666-6666-6666-666666666666"
PART_ID = "11111111-1111-1111-1111-111111111111"
TEAM_UUID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"

TOKENS = {
    "admin-token": (
        {"sub": ADMIN_ID, "email": "admin@sazverse.dev"},
        {"id": ADMIN_ID, "full_name": "Admin User", "account_status": "active"},
        ["admin"],
    ),
    "eval-token": (
        {"sub": EVAL_ID, "email": "evaluator@sazverse.dev"},
        {"id": EVAL_ID, "full_name": "Evaluator User", "account_status": "active"},
        ["evaluator"],
    ),
    "part-token": (
        {"sub": PART_ID, "email": "participant@sazverse.dev"},
        {"id": PART_ID, "full_name": "Participant User", "account_status": "active"},
        ["participant"],
    ),
}


def _supabase_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url="https://avjezfukuimxmjibcwaw.supabase.co",
    )


def _fake_verify(token: str, settings=None, **kwargs):
    if token not in TOKENS:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Invalid authentication token.")
    return TOKENS[token][0]


def _fake_profile_roles(user_id: str):
    for claims, profile, roles in TOKENS.values():
        if claims["sub"] == user_id:
            return profile, roles
    return None, []


class _PagedQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
        self._filters: list[tuple[str, object]] = []
        self._range: tuple[int, int] | None = None
        self._limit: int | None = None
        self._op = "select"
        self._payload: dict | None = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload: dict):
        self._op = "insert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def update(self, payload: dict):
        self._op = "update"
        self._payload = payload
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def execute(self):
        table_rows = self.store.setdefault(self.table, [])
        if self._op == "insert":
            row = {"id": self._payload.get("id") or str(uuid.uuid4()), **(self._payload or {})}
            table_rows.append(row)
            return SimpleNamespace(data=[row])
        rows = [
            r
            for r in table_rows
            if all(str(r.get(c)) == str(v) for c, v in self._filters)
        ]
        if self._op == "delete":
            self.store[self.table] = [r for r in table_rows if r not in rows]
            return SimpleNamespace(data=rows)
        if self._op == "update":
            for r in rows:
                r.update(self._payload or {})
            return SimpleNamespace(data=rows)
        if self._range is not None:
            start, end = self._range
            rows = rows[start : end + 1]
        if self._limit is not None:
            rows = rows[: self._limit]
        return SimpleNamespace(data=rows)


class _PagedSupabase:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _PagedQuery:
        return _PagedQuery(self.store, name)


def _build_confirmed_store() -> dict[str, list[dict]]:
    teams = []
    team_members = []
    projects = []
    # Create 600 teams (> 500 page size -> forces multi-page `.range()` fetch!)
    for idx in range(600):
        tid = f"team-{idx:04d}"
        teams.append(
            {
                "id": tid,
                "team_name": f"Team {idx}",
                "college_name": "College",
                "department": "CSE",
                "created_at": f"2026-01-01T00:00:{idx % 60:02d}Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        )
        team_members.append(
            {
                "team_id": tid,
                "participant_id": f"p-{idx}-a",
                "member_role": "leader",
                "joined_at": "2026-01-01T00:00:00Z",
            }
        )
        # Flag team-0005 with 3 rows (violates max team size 2!)
        if idx == 5:
            for extra in ("b", "c"):
                team_members.append(
                    {
                        "team_id": tid,
                        "participant_id": f"p-{idx}-{extra}",
                        "member_role": "member",
                        "joined_at": "2026-01-01T00:01:00Z",
                    }
                )
        projects.append(
            {
                "id": f"proj-{idx:04d}",
                "team_id": tid,
                "hackathon_id": "hack-1",
                "project_title": f"Project {idx}",
                "description": "",
                "problem_statement": "",
                "solution": "",
                "tech_stack": ["Python"],
                "ai_tools": ["LLM"],
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        )

    return {
        "domains": [
            {
                "id": "dddddddd-dddd-dddd-dddd-dddddddddddd",
                "name": "Healthcare & Life Sciences",
                "description": "Clinical triage and diagnostics AI agents.",
                "is_active": True,
                "created_at": "2026-01-01T00:00:00Z",
            }
        ],
        "hackathons": [
            {
                "id": "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh",
                "hackathon_name": "SA-ZVERSE-AI",
                "description": "Hackathon registration and evaluation platform.",
                "max_team_size": 2,
                "status": "registration_open",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        ],
        "profiles": [
            {"id": ADMIN_ID, "full_name": "Admin User", "account_status": "active", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"id": EVAL_ID, "full_name": "Evaluator User", "account_status": "active", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"id": PART_ID, "full_name": "Participant User", "account_status": "active", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
        ],
        "user_roles": [
            {"user_id": ADMIN_ID, "role": "admin", "created_at": "2026-01-01T00:00:00Z"},
            {"user_id": EVAL_ID, "role": "evaluator", "created_at": "2026-01-01T00:00:00Z"},
            {"user_id": PART_ID, "role": "participant", "created_at": "2026-01-01T00:00:00Z"},
        ],
        # Registration auto-assigns the default lead evaluator for L1 and L2, so the
        # confirmed `evaluators` table must be populated exactly as in production.
        "evaluators": [
            {
                "id": EVAL_RECORD_ID,
                "profile_id": EVAL_ID,
                "designation": "Lead Evaluator",
                "organization": "SA-ZVERSE-AI",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        ],
        "evaluator_assignments": [],
        "teams": teams,
        "team_members": team_members,
        "projects": projects,
        "evaluations": [
            {
                "id": "eval-1",
                "assignment_id": "assign-1",
                "rubric_version_id": "rubric-1",
                "evaluation_status": "finalized",
                "total_score": 88.5,
                "finalized_at": "2026-01-02T00:00:00Z",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-02T00:00:00Z",
            }
        ],
        "rankings": [
            {
                "id": "rank-1",
                "hackathon_id": "hack-1",
                "project_id": "proj-0000",
                "evaluation_id": "eval-1",
                "rank_position": 1,
                "total_score": 88.5,
                "score_15_marks": 13,
                "score_10_marks": 9,
                "presentation_score": 4.5,
                "created_at": "2026-01-02T00:00:00Z",
            }
        ],
    }


@pytest.fixture
def supabase_mode_client():
    app.dependency_overrides[get_settings] = _supabase_settings
    store = _build_confirmed_store()
    fake_sb = _PagedSupabase(store)
    with (
        patch("app.core.supabase_auth.verify_supabase_access_token", side_effect=_fake_verify),
        patch("app.core.supabase_auth._fetch_profile_and_roles", side_effect=_fake_profile_roles),
        patch("app.routers.admin.get_supabase_client", return_value=fake_sb),
        patch("app.routers.auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.participant.get_supabase_client", return_value=fake_sb),
        patch("app.routers.evaluator.get_supabase_client", return_value=fake_sb),
        patch(
            "app.routers.participant.drive_playback_service",
            GoogleDrivePlaybackService(
                Settings(
                    environment="development",
                    jwt_secret_key="",
                    google_oauth_client_id="",
                    google_oauth_client_secret="",
                    google_oauth_refresh_token="",
                    google_drive_organizer_folder_id="",
                )
            ),
        ),
    ):
        yield TestClient(app), store
    app.dependency_overrides.clear()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_supabase_mode_disables_legacy_auth_and_protects_tokens(supabase_mode_client) -> None:
    c, store = supabase_mode_client
    assert c.post("/api/auth/login", json={"username": "a", "password": "b"}).status_code == 410
    assert (
        c.post(
            "/api/auth/signup",
            json={"full_name": "A", "email": "a@example.com", "username": "usera", "password": "Password@1"},
        ).status_code
        == 410
    )
    assert c.post("/api/auth/password-reset", json={"username": "a@example.com"}).status_code == 410

    # Unauthenticated / forged token rejected on protected routes
    assert c.get("/api/evaluator/me").status_code == 401
    assert c.get("/api/admin/supabase/summary", headers=_hdr("bad-token")).status_code == 401
    assert c.post("/api/auth/acceptance", json={"brochure_version": "v1", "rules_version": "v1"}).status_code == 401

    # Acceptance updates only the authenticated user's public.profiles row
    acc = c.post(
        "/api/auth/acceptance",
        headers=_hdr("part-token"),
        json={
            "identity": {"id": EVAL_ID},
            "brochure_version": "v1",
            "rules_version": "v1",
        },
    )
    assert acc.status_code == 200
    acc_body = acc.json()
    assert acc_body["accepted"] is True
    assert acc_body["accepted_terms"] is True
    assert acc_body["user_id"] == PART_ID
    assert acc_body["accepted_at"]
    part_profile = next(p for p in store["profiles"] if p["id"] == PART_ID)
    eval_profile = next(p for p in store["profiles"] if p["id"] == EVAL_ID)
    assert part_profile["accepted_terms"] is True
    assert part_profile["accepted_at"] == acc_body["accepted_at"]
    assert not eval_profile.get("accepted_terms", False)

    # /api/auth/supabase/me succeeds with verified Supabase claims + DB roles + acceptance fields
    me = c.get("/api/auth/supabase/me", headers=_hdr("eval-token"))
    assert me.status_code == 200
    assert me.json()["role"] == "evaluator"
    assert me.json()["auth_provider"] == "supabase"
    assert me.json()["accepted_terms"] is False
    assert me.json()["accepted_at"] is None


def test_supabase_mode_participant_routes_enforce_rbac_team_limit_and_fail_closed(
    supabase_mode_client,
) -> None:
    c, store = supabase_mode_client

    # Wrong role blocked with 403
    assert c.get("/api/participant/dashboard", headers=_hdr("eval-token")).status_code == 403
    assert (
        c.post(
            "/api/participant/demo-video",
            headers=_hdr("eval-token"),
            json={"demo_video_url": "https://drive.google.com/file/d/1AbCDefGhIjKlMnOpQrStUvWxYz/view"},
        ).status_code
        == 403
    )

    # Team size > 2 rejected with 422 even in AUTH_MODE=supabase
    too_big = c.post(
        "/api/participant/registration",
        headers=_hdr("part-token"),
        json={
            "team": {
                "teamName": "Oversized",
                "teamSize": 3,
                "leaderName": "Leader",
                "leaderEmail": "leader@example.com",
                "members": [],
            },
            "project": {
                "projectTitle": "Title",
                "domain": "Healthcare AI",
                "problemStatement": "Problem",
            },
        },
    )
    assert too_big.status_code == 422

    # Valid solo registration succeeds against Supabase schema (201)
    reg_ok = c.post(
        "/api/participant/registration",
        headers=_hdr("part-token"),
        json={
            "team": {
                "teamName": "Valid Solo",
                "teamSize": 1,
                "collegeName": "Demo College",
                "department": "CSE",
                "leaderName": "Leader",
                "leaderEmail": "participant@sazverse.dev",
                "members": [],
            },
            "project": {
                "projectTitle": "Title",
                "domain": "dddddddd-dddd-dddd-dddd-dddddddddddd",
                "problemStatement": "Problem",
            },
        },
    )
    assert reg_ok.status_code == 201, f"{reg_ok.status_code}: {reg_ok.text}"
    assert reg_ok.json()["domain_id"] == "dddddddd-dddd-dddd-dddd-dddddddddddd"
    # Automatic L1 + L2 evaluator assignments are created for the new project.
    created_assignments = [
        row
        for row in store["evaluator_assignments"]
        if row.get("project_id") == reg_ok.json()["project_id"]
    ]
    assert sorted(row["evaluation_level"] for row in created_assignments) == ["L1", "L2"]
    assert {row["evaluator_id"] for row in created_assignments} == {EVAL_RECORD_ID}

    domains_resp = c.get("/api/participant/domains")
    assert domains_resp.status_code == 200
    assert len(domains_resp.json()["domains"]) == 1
    assert c.get("/api/participant/dashboard", headers=_hdr("part-token")).status_code == 200
    assert c.get("/api/participant/files/1AbCDefGhIjKlMnOpQrStUvWxYz", headers=_hdr("part-token")).status_code == 404
    assert (
        c.post(
            "/api/participant/demo-video",
            headers=_hdr("part-token"),
            json={"demo_video_url": "https://drive.google.com/file/d/1AbCDefGhIjKlMnOpQrStUvWxYz/view"},
        ).status_code
        == 200
    )
    assert (
        c.post(
            "/api/participant/drive-folder",
            headers=_hdr("part-token"),
            json={"folder_url": "https://drive.google.com/drive/folders/1FolderAbCDefGhIjKlMnOpQrSt"},
        ).status_code
        == 503
    )
    assert (
        c.post(
            f"/api/participant/teams/{TEAM_UUID}/members",
            headers=_hdr("part-token"),
            json={"name": "M2", "email": "m2@example.com", "phone": "9999999999"},
        ).status_code
        == 404
    )
    assert (
        c.post(
            f"/api/participant/teams/{TEAM_UUID}/join",
            headers=_hdr("part-token"),
            json={"invitation_id": str(uuid.uuid4())},
        ).status_code
        == 404
    )
    assert (
        c.post(
            f"/api/participant/invitations/{uuid.uuid4()}/accept",
            headers=_hdr("part-token"),
        ).status_code
        == 404
    )


def test_supabase_mode_evaluator_routes_fail_closed_without_leaking_projects(
    supabase_mode_client,
) -> None:
    c, _ = supabase_mode_client

    # Participant forbidden on evaluator routes
    assert c.get("/api/evaluator/me", headers=_hdr("part-token")).status_code == 403
    assert c.get("/api/evaluator/teams", headers=_hdr("part-token")).status_code == 403

    # Identity endpoints work via verified Supabase Auth claims + profiles
    me_resp = c.get("/api/evaluator/me", headers=_hdr("eval-token"))
    assert me_resp.status_code == 200
    assert me_resp.json()["id"] == EVAL_ID
    assert c.post("/api/evaluator/logout", headers=_hdr("eval-token")).status_code == 200

    # All 7 remaining evaluator routes run against the 28-table schema with strict assignment scoping
    assert c.get("/api/evaluator/stage-status", headers=_hdr("eval-token")).status_code == 200
    assert c.get("/api/evaluator/stage-status", headers=_hdr("admin-token")).status_code == 200
    assert c.get("/api/evaluator/dashboard-summary", headers=_hdr("eval-token")).status_code == 200
    assert c.get("/api/evaluator/dashboard-summary", headers=_hdr("admin-token")).status_code == 200
    assert c.get(f"/api/evaluator/teams/{TEAM_UUID}/evaluation-detail", headers=_hdr("eval-token")).status_code == 404
    assert c.get(f"/api/evaluator/teams/{TEAM_UUID}/evaluation-detail", headers=_hdr("admin-token")).status_code == 404
    assert c.get("/api/evaluator/ranking-history", headers=_hdr("eval-token")).json() == []
    assert c.get("/api/evaluator/history", headers=_hdr("eval-token")).json() == {"items": [], "total": 0}

    # Verified read routes return scoped empty/not-found results without leaking unassigned projects
    assert c.get("/api/evaluator/notifications", headers=_hdr("eval-token")).status_code == 200
    assert c.get("/api/evaluator/teams", headers=_hdr("eval-token")).json()["total"] == 0
    assert c.get("/api/evaluator/teams", headers=_hdr("admin-token")).json()["total"] == 600
    assert c.get("/api/evaluator/rankings", headers=_hdr("eval-token")).status_code == 200
    assert c.get("/api/evaluator/rubric", headers=_hdr("eval-token")).status_code == 404
    assert c.get(f"/api/evaluator/teams/{TEAM_UUID}/project", headers=_hdr("eval-token")).status_code == 404
    assert c.get(f"/api/evaluator/teams/{TEAM_UUID}/evaluation", headers=_hdr("eval-token")).status_code == 404
    assert c.get("/api/evaluator/files/1AbCDefGhIjKlMnOpQrStUvWxYz", headers=_hdr("eval-token")).status_code == 404

    scores_body = {"scores": {}, "comments": ""}
    assert (
        c.put(f"/api/evaluator/teams/{TEAM_UUID}/evaluation/draft", headers=_hdr("eval-token"), json=scores_body).status_code
        == 404
    )
    assert (
        c.post(f"/api/evaluator/teams/{TEAM_UUID}/evaluation/finalize", headers=_hdr("eval-token"), json=scores_body).status_code
        == 404
    )
    assert (
        c.post(
            f"/api/evaluator/teams/{TEAM_UUID}/evaluation/correction-request",
            headers=_hdr("eval-token"),
            json={"reason": "Typo correction verification reason."},
        ).status_code
        == 404
    )
    # Manual ranking adjust returns 404 for unknown team; submit returns 403 while Level 2 is locked
    assert (
        c.patch(
            f"/api/evaluator/rankings/{TEAM_UUID}/adjust",
            headers=_hdr("eval-token"),
            json={"updatedRank": 1, "reason": "Confirmed manual tie-break adjustment."},
        ).status_code
        == 404
    )
    assert (
        c.post(
            "/api/evaluator/rankings/submit",
            headers=_hdr("eval-token"),
            json={"note": "Submitting finalized provisional rankings."},
        ).status_code
        == 403
    )


def test_supabase_mode_admin_routes_and_confirmed_summary_pagination(
    supabase_mode_client,
) -> None:
    c, _ = supabase_mode_client

    # RBAC enforced on admin endpoints
    for token in ("part-token", "eval-token"):
        assert c.get("/api/admin/dashboard", headers=_hdr(token)).status_code == 403
        assert c.get("/api/admin/supabase/summary", headers=_hdr(token)).status_code == 403
        assert (
            c.post(
                f"/api/admin/evaluations/{TEAM_UUID}/correction-approval",
                headers=_hdr(token),
                json={"approved": True},
            ).status_code
            == 403
        )

    # Full dashboard runs against Supabase 28-table schema; correction-approval returns 404 if absent
    dash_resp = c.get("/api/admin/dashboard", headers=_hdr("admin-token"))
    assert dash_resp.status_code == 200
    assert dash_resp.json()["overview"]["totalRegisteredTeams"] == 600
    assert dash_resp.json()["correctionRequests"] == []
    assert (
        c.post(
            f"/api/admin/evaluations/{TEAM_UUID}/correction-approval",
            headers=_hdr("admin-token"),
            json={"approved": True},
        ).status_code
        == 404
    )

    # Confirmed-only summary reads ALL 600 teams across pages and flags oversized team-0005
    summary_resp = c.get("/api/admin/supabase/summary", headers=_hdr("admin-token"))
    assert summary_resp.status_code == 200
    body = summary_resp.json()
    assert body["schemaStatus"] == "confirmed_all_26_tables"
    assert body["maxTeamSize"] == 2
    assert body["counts"]["teams"] == 600
    assert body["counts"]["teamMembers"] == 602
    assert body["counts"]["projects"] == 600
    assert body["rolesBreakdown"] == {"admin": 1, "evaluator": 1, "participant": 1}
    assert body["evaluationStatusBreakdown"] == {"finalized": 1}
    assert len(body["teamsExceedingMaxSize"]) == 1
    assert body["teamsExceedingMaxSize"][0]["teamId"] == "team-0005"
    assert body["teamsExceedingMaxSize"][0]["memberCount"] == 3
    assert body["unconfirmedTables"] == []
