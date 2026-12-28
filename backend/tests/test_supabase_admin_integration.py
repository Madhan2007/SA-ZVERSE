"""
Offline tests for complete Supabase-mode Admin integration:
- GET /api/admin/dashboard (exact shape expected by AdminDashboardPage.jsx)
- evaluation_correction_requests filtering (pending only; approved/rejected excluded)
- POST /api/admin/evaluations/{team_id}/correction-approval (approve/reject + history)
- POST /api/admin/supabase/rankings/generate (Migration 020 user-scoped RPC + protection rules)

Zero live Supabase connections, zero SQL execution, zero secret exposure.
"""

from __future__ import annotations

import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app

FAKE_SUPABASE_URL = "https://mock-admin.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SB_JWT_SECRET = "supabase-admin-test-hs256-secret-32chars-min!!"

ADMIN_ID = "55555555-5555-5555-5555-555555555555"
EVAL_PROFILE_ID = "44444444-4444-4444-4444-444444444444"
EVAL_ID = "eeee4444-4444-4444-4444-444444444444"
P1_PROFILE_ID = "11111111-1111-1111-1111-111111111111"
P2_PROFILE_ID = "22222222-2222-2222-2222-222222222222"
P3_PROFILE_ID = "33333333-3333-3333-3333-333333333333"
PART1_ID = "aaaa1111-1111-1111-1111-111111111111"
PART2_ID = "aaaa2222-2222-2222-2222-222222222222"
PART3_ID = "aaaa3333-3333-3333-3333-333333333333"
HACKATHON_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
DOMAIN_1_ID = "dddd1111-1111-1111-1111-111111111111"
DOMAIN_2_ID = "dddd2222-2222-2222-2222-222222222222"
TEAM_1_ID = "tttt1111-1111-1111-1111-111111111111"
TEAM_2_ID = "tttt2222-2222-2222-2222-222222222222"
TEAM_3_ID = "tttt3333-3333-3333-3333-333333333333"
PROJ_1_ID = "pppp1111-1111-1111-1111-111111111111"
PROJ_2_ID = "pppp2222-2222-2222-2222-222222222222"
ASSIGN_1_ID = "ssss1111-1111-1111-1111-111111111111"
ASSIGN_2_ID = "ssss2222-2222-2222-2222-222222222222"
EVAL_1_ID = "vvvv1111-1111-1111-1111-111111111111"
EVAL_2_ID = "vvvv2222-2222-2222-2222-222222222222"
CR_PENDING_ID = "cccc1111-1111-1111-1111-111111111111"
CR_APPROVED_ID = "cccc2222-2222-2222-2222-222222222222"
CR_REJECTED_ID = "cccc3333-3333-3333-3333-333333333333"
RUBRIC_ID = "rrrr1111-1111-1111-1111-111111111111"
RANKING_1_ID = "kkkk1111-1111-1111-1111-111111111111"


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_publishable_key="fake-publishable-key-for-tests",
        supabase_jwt_audience="authenticated",
        supabase_jwt_secret=FAKE_SB_JWT_SECRET,
        level1_required_finalizations=1,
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


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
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
        rows = self.store.setdefault(self.table, [])
        if self._op == "insert":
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
        if self._order_col:
            matched.sort(key=lambda r: str(r.get(self._order_col) or ""))
        if self._range is not None:
            s, e = self._range
            matched = matched[s : e + 1]
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=[dict(r) for r in matched])


class _FakeSupabase:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.store, name)


def _build_store() -> dict[str, list[dict]]:
    return {
        "profiles": [
            {"id": ADMIN_ID, "full_name": "Admin Chief", "account_status": "active"},
            {"id": EVAL_PROFILE_ID, "full_name": "Dr. Evaluator", "account_status": "active"},
            {"id": P1_PROFILE_ID, "full_name": "Alice Leader", "account_status": "active"},
            {"id": P2_PROFILE_ID, "full_name": "Bob Member", "account_status": "active"},
            {"id": P3_PROFILE_ID, "full_name": "Carol Leader", "account_status": "active"},
        ],
        "user_roles": [
            {"user_id": ADMIN_ID, "role": "admin"},
            {"user_id": EVAL_PROFILE_ID, "role": "evaluator"},
            {"user_id": P1_PROFILE_ID, "role": "participant"},
            {"user_id": P2_PROFILE_ID, "role": "participant"},
            {"user_id": P3_PROFILE_ID, "role": "participant"},
        ],
        "participants": [
            {"id": PART1_ID, "profile_id": P1_PROFILE_ID, "phone": "9000000001"},
            {"id": PART2_ID, "profile_id": P2_PROFILE_ID, "phone": "9000000002"},
            {"id": PART3_ID, "profile_id": P3_PROFILE_ID, "phone": "9000000003"},
        ],
        "evaluators": [
            {
                "id": EVAL_ID,
                "profile_id": EVAL_PROFILE_ID,
                "designation": "Faculty Lead",
                "organization": "SA-ZVERSE-AI",
            }
        ],
        "hackathons": [
            {
                "id": HACKATHON_ID,
                "hackathon_name": "SA-ZVERSE-AI 2026",
                "status": "registration_open",
                "max_team_size": 2,
                "registration_start": "2026-01-01T00:00:00Z",
                "registration_end": "2027-01-01T00:00:00Z",
            }
        ],
        "domains": [
            {"id": DOMAIN_1_ID, "name": "Healthcare & Life Sciences", "is_active": True},
            {"id": DOMAIN_2_ID, "name": "Legacy Track", "is_active": False},
        ],
        "teams": [
            {
                "id": TEAM_1_ID,
                "team_name": "Alpha Agents",
                "college_name": "College A",
                "department": "CSE",
                "created_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": TEAM_2_ID,
                "team_name": "Beta Bots",
                "college_name": "College B",
                "department": "AIML",
                "created_at": "2026-01-02T00:00:00Z",
            },
            {
                "id": TEAM_3_ID,
                "team_name": "Gamma Solo",
                "college_name": "College C",
                "department": "ECE",
                "created_at": "2026-01-03T00:00:00Z",
            },
        ],
        "team_members": [
            {"team_id": TEAM_1_ID, "participant_id": PART1_ID, "member_role": "leader"},
            {"team_id": TEAM_1_ID, "participant_id": PART2_ID, "member_role": "member"},
            {"team_id": TEAM_2_ID, "participant_id": PART3_ID, "member_role": "leader"},
        ],
        "projects": [
            {
                "id": PROJ_1_ID,
                "team_id": TEAM_1_ID,
                "hackathon_id": HACKATHON_ID,
                "domain_id": DOMAIN_1_ID,
                "project_title": "Triage Copilot",
                "problem_statement": "Slow triage.",
                "objectives": "Speed up triage safely.",
                "tech_stack": ["FastAPI", "React"],
                "ai_tools": ["Gemini"],
            },
            {
                "id": PROJ_2_ID,
                "team_id": TEAM_2_ID,
                "hackathon_id": HACKATHON_ID,
                "domain_id": DOMAIN_1_ID,
                "project_title": "Agri Agent",
                "problem_statement": "Crop loss.",
                "objectives": "Early pest warning.",
                "tech_stack": ["Python"],
                "ai_tools": [],
            },
        ],
        "project_submissions": [
            {
                "id": str(uuid.uuid4()),
                "project_id": PROJ_1_ID,
                "video_url": "https://drive.google.com/file/d/1AdminVidTest000001/view",
                "video_file_id": "1AdminVidTest000001",
                "source_video_url": "https://drive.google.com/file/d/1AdminVidTest000001/view",
                "copied_file_id": "1OrgCopiedTest00001",
                "copied_file_url": "https://drive.google.com/file/d/1OrgCopiedTest00001/view",
                "copy_status": "copied",
                "submission_status": "submitted",
            },
            {
                "id": str(uuid.uuid4()),
                "project_id": PROJ_2_ID,
                "video_url": None,
                "video_file_id": None,
                "copy_status": "none",
                "submission_status": "submitted",
            },
        ],
        "project_documents": [
            {
                "id": str(uuid.uuid4()),
                "project_id": PROJ_1_ID,
                "document_type": "report",
                "document_url": "https://example.com/report.pdf",
                "created_at": "2026-01-01T00:00:00Z",
            },
            {
                "id": str(uuid.uuid4()),
                "project_id": PROJ_1_ID,
                "document_type": "other",
                "document_url": "https://example.com/arch.png",
                "created_at": "2026-01-01T00:00:00Z",
            },
        ],
        "project_links": [
            {
                "id": str(uuid.uuid4()),
                "project_id": PROJ_1_ID,
                "link_type": "github",
                "link_url": "https://github.com/org/triage",
                "created_at": "2026-01-01T00:00:00Z",
            }
        ],
        "evaluator_assignments": [
            {
                "id": ASSIGN_1_ID,
                "evaluator_id": EVAL_ID,
                "project_id": PROJ_1_ID,
                "evaluation_level": "L1",
                "assignment_status": "completed",
            },
            {
                "id": ASSIGN_2_ID,
                "evaluator_id": EVAL_ID,
                "project_id": PROJ_2_ID,
                "evaluation_level": "L1",
                "assignment_status": "in_progress",
            },
        ],
        "evaluations": [
            {
                "id": EVAL_1_ID,
                "assignment_id": ASSIGN_1_ID,
                "rubric_version_id": RUBRIC_ID,
                "evaluation_status": "finalized",
                "total_score": 88.5,
                "finalized_at": "2026-01-05T00:00:00Z",
                "updated_at": "2026-01-05T00:00:00Z",
            },
            {
                "id": EVAL_2_ID,
                "assignment_id": ASSIGN_2_ID,
                "rubric_version_id": RUBRIC_ID,
                "evaluation_status": "finalized",
                "total_score": 76.0,
                "finalized_at": "2026-01-06T00:00:00Z",
                "updated_at": "2026-01-06T00:00:00Z",
            },
        ],
        "evaluation_correction_requests": [
            {
                "id": CR_PENDING_ID,
                "evaluation_id": EVAL_1_ID,
                "requested_by": EVAL_PROFILE_ID,
                "reason": "Typo in architecture mark",
                "status": "pending",
                "created_at": "2026-01-07T00:00:00Z",
            },
            {
                "id": CR_APPROVED_ID,
                "evaluation_id": EVAL_1_ID,
                "requested_by": EVAL_PROFILE_ID,
                "reason": "Old approved request",
                "status": "approved",
                "created_at": "2026-01-04T00:00:00Z",
                "reviewed_at": "2026-01-04T01:00:00Z",
            },
            {
                "id": CR_REJECTED_ID,
                "evaluation_id": EVAL_2_ID,
                "requested_by": EVAL_PROFILE_ID,
                "reason": "Old rejected request",
                "status": "rejected",
                "created_at": "2026-01-03T00:00:00Z",
                "reviewed_at": "2026-01-03T01:00:00Z",
            },
        ],
        "evaluation_correction_history": [],
        "rankings": [
            {
                "id": RANKING_1_ID,
                "hackathon_id": HACKATHON_ID,
                "project_id": PROJ_1_ID,
                "evaluation_id": EVAL_1_ID,
                "rank_position": 1,
                "final_rank": 1,
                "total_score": 88.5,
                "score_15_marks": 52,
                "score_10_marks": 17,
                "presentation_score": 4.5,
                "manual_adjustment_reason": "Verified top demo",
                "submitted_to_admin": True,
                "submission_note": "Finalized batch",
                "updated_at": "2026-01-08T00:00:00Z",
            }
        ],
        "ranking_audit_history": [
            {
                "id": "aud-1",
                "ranking_id": RANKING_1_ID,
                "project_id": PROJ_1_ID,
                "action": "generated",
                "actor_id": ADMIN_ID,
                "previous_rank": None,
                "new_rank": 1,
                "reason": "Initial L1 ranking generated via upsert RPC",
                "created_at": "2026-01-08T00:00:00Z",
            }
        ],
        "rubric_versions": [
            {
                "id": RUBRIC_ID,
                "version_number": 1,
                "rubric_name": "SA-ZVERSE-AI Rubric",
                "approval_status": "proposed",
            }
        ],
        "evaluation_criteria": [
            {"id": "c1", "rubric_version_id": RUBRIC_ID, "criterion_name": "Problem Relevance", "max_marks": 10, "display_order": 1},
            {"id": "c2", "rubric_version_id": RUBRIC_ID, "criterion_name": "Presentation", "max_marks": 5, "display_order": 2},
        ],
        "announcements": [
            {
                "id": "ann-1",
                "title": "Submissions Open",
                "message": "Submit before Friday.",
                "announcement_status": "published",
                "published_at": "2026-01-01T12:00:00Z",
                "created_at": "2026-01-01T12:00:00Z",
            }
        ],
    }


@pytest.fixture
def env():
    store = _build_store()
    fake_sb = _FakeSupabase(store)
    settings = _make_settings()
    app.dependency_overrides[get_settings] = lambda: settings
    with (
        patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.admin.get_supabase_client", return_value=fake_sb),
    ):
        yield TestClient(app), store, fake_sb
    app.dependency_overrides.clear()


def test_admin_dashboard_rbac_real_metrics_and_pending_correction_filtering(env) -> None:
    client, _, _ = env
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))
    eval_hdr = _hdr(_token(EVAL_PROFILE_ID, "eval@sazverse.dev"))
    part_hdr = _hdr(_token(P1_PROFILE_ID, "p1@sazverse.dev"))

    assert client.get("/api/admin/dashboard").status_code == 401
    assert client.get("/api/admin/dashboard", headers=part_hdr).status_code == 403
    assert client.get("/api/admin/dashboard", headers=eval_hdr).status_code == 403

    resp = client.get("/api/admin/dashboard", headers=admin_hdr)
    assert resp.status_code == 200
    body = resp.json()

    assert body["overview"] == {
        "totalRegisteredTeams": 3,
        "projectSubmissions": 2,
        "evaluationsCompleted": 2,
        "pendingEvaluations": 0,
        "resultsPublicationStatus": "Submitted for Admin Review",
    }
    assert len(body["teams"]) == 3
    team1 = next(t for t in body["teams"] if t["teamId"] == TEAM_1_ID)
    assert team1["teamSize"] == "2"
    assert team1["leaderName"] == "Alice Leader"
    assert len(team1["members"]) == 1
    assert team1["members"][0]["name"] == "Bob Member"
    assert team1["level1Status"] == "CORRECTION_REQUESTED"
    assert team1["level2Status"] == "SUBMITTED_TO_ADMIN"
    assert team1["project"]["domain"] == "Healthcare & Life Sciences"
    assert team1["project"]["objectives"] == "Speed up triage safely."
    assert team1["project"]["demoVideoStatus"] == "Copied"
    assert team1["project"]["demoVideoAccessVerified"] is True
    assert [a["name"] for a in team1["project"]["architectureImage"]] == ["arch.png"]
    assert [d["name"] for d in team1["project"]["documentation"]] == ["report.pdf"]

    # ONLY pending correction requests appear (approved & rejected excluded)
    assert len(body["correctionRequests"]) == 1
    cr = body["correctionRequests"][0]
    assert cr["id"] == CR_PENDING_ID
    assert cr["teamId"] == TEAM_1_ID
    assert cr["status"] == "pending"
    assert cr["reason"] == "Typo in architecture mark"

    # Real evaluator, ranking, audit history, settings, and permissions
    assert body["evaluator"]["account"]["name"] == "Dr. Evaluator"
    assert body["evaluator"]["account"]["status"] == "Active"
    assert body["evaluator"]["level1Progress"]["completed"] == 2
    assert body["evaluator"]["level2Progress"]["completed"] == 1
    assert body["ranking"]["recommendations"][0]["recommendedRank"] == "#1"
    assert body["ranking"]["history"][0]["action"] == "GENERATED"
    assert body["ranking"]["history"][0]["actor"] == "Admin Chief"
    assert body["settings"]["eventConfiguration"]["eventName"] == "SA-ZVERSE-AI 2026"
    assert {d["name"]: d["status"] for d in body["settings"]["domains"]} == {
        "Healthcare & Life Sciences": "Active",
        "Legacy Track": "Inactive",
    }
    assert body["settings"]["rubric"]["approvalStatus"] == "proposed"
    assert body["settings"]["announcements"][0]["title"] == "Submissions Open"
    assert body["permissions"]["canManageEvaluatorAccess"] is True


def test_admin_correction_approval_and_rejection_log_history_and_clear_pending(env) -> None:
    client, store, _ = env
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))

    # Approve pending request on TEAM_1_ID -> reopens finalized -> draft, logs 'reopened'
    approve_resp = client.post(
        f"/api/admin/evaluations/{TEAM_1_ID}/correction-approval",
        headers=admin_hdr,
        json={"approved": True, "note": "Reopening for typo fix"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "DRAFT"
    assert approve_resp.json()["correctionStatus"] == "approved"
    assert store["evaluations"][0]["total_score"] == 88.5
    assert store["evaluations"][0]["evaluation_status"] == "draft"
    assert store["evaluation_correction_history"][-1]["action"] == "reopened"

    # Dashboard no longer shows the approved request as pending
    dash = client.get("/api/admin/dashboard", headers=admin_hdr)
    assert dash.json()["correctionRequests"] == []
    team1 = next(t for t in dash.json()["teams"] if t["teamId"] == TEAM_1_ID)
    assert team1["level1Status"] == "DRAFT"

    # Double-decision returns 409
    assert (
        client.post(
            f"/api/admin/evaluations/{TEAM_1_ID}/correction-approval",
            headers=admin_hdr,
            json={"approved": False},
        ).status_code
        == 409
    )

    # Reject flow: add pending request for TEAM_2_ID, reject -> stays finalized & logs 'rejected'
    new_cr_id = str(uuid.uuid4())
    store["evaluation_correction_requests"].append(
        {
            "id": new_cr_id,
            "evaluation_id": EVAL_2_ID,
            "requested_by": EVAL_PROFILE_ID,
            "reason": "Want score change",
            "status": "pending",
            "created_at": "2026-01-09T00:00:00Z",
        }
    )
    reject_resp = client.post(
        f"/api/admin/evaluations/{TEAM_2_ID}/correction-approval",
        headers=admin_hdr,
        json={"approved": False, "note": "Marks verified final"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "FINALIZED"
    assert reject_resp.json()["correctionStatus"] == "rejected"
    assert store["evaluations"][1]["evaluation_status"] == "finalized"
    assert store["evaluation_correction_history"][-1]["action"] == "rejected"


def test_admin_generate_rankings_uses_migration_020_user_scoped_rpc_and_blocks_duplicates(env) -> None:
    client, _, _ = env
    admin_token = _token(ADMIN_ID, "admin@sazverse.dev")
    admin_hdr = _hdr(admin_token)
    eval_hdr = _hdr(_token(EVAL_PROFILE_ID, "eval@sazverse.dev"))

    assert (
        client.post(
            f"/api/admin/supabase/rankings/generate?hackathonId={HACKATHON_ID}",
            headers=eval_hdr,
        ).status_code
        == 403
    )

    class _FakeRpcError(Exception):
        def __init__(self, code: str, message: str) -> None:
            self.code = code
            self.message = message
            super().__init__(message)

    class _FakeRpcClient:
        def __init__(self, exc: Exception | None = None) -> None:
            self.calls: list[tuple[str, dict]] = []
            self.exc = exc

        def rpc(self, fn_name: str, params: dict):
            self.calls.append((fn_name, params))
            exc = self.exc

            class _Runner:
                def execute(self):
                    if exc:
                        raise exc
                    return SimpleNamespace(data=None)

            return _Runner()

    # 1. Duplicate finalized L1 evaluations error from Migration 020 RPC -> HTTP 409
    dup_rpc = _FakeRpcClient(
        _FakeRpcError(
            "23514",
            "Cannot regenerate rankings for hackathon h: one or more projects have multiple finalized L1 evaluations.",
        )
    )
    with patch(
        "app.routers.admin.get_user_scoped_supabase_client", return_value=dup_rpc
    ) as mock_scoped:
        dup_resp = client.post(
            f"/api/admin/supabase/rankings/generate?hackathonId={HACKATHON_ID}",
            headers=admin_hdr,
        )
    mock_scoped.assert_called_once_with(admin_token)
    assert dup_resp.status_code == 409
    assert dup_rpc.calls == [("generate_l1_rankings", {"target_hackathon_id": HACKATHON_ID})]

    # 2. Successful Migration 020 RPC preserves existing rankings and returns overview
    ok_rpc = _FakeRpcClient()
    with patch("app.routers.admin.get_user_scoped_supabase_client", return_value=ok_rpc):
        ok_resp = client.post(
            f"/api/admin/supabase/rankings/generate?hackathonId={HACKATHON_ID}",
            headers=admin_hdr,
        )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["generatedCount"] == 1
    assert ok_resp.json()["rankings"][0]["finalRank"] == 1


def test_admin_registration_status_control_and_preservation(env) -> None:
    client, store, fake_sb = env
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))
    eval_hdr = _hdr(_token(EVAL_PROFILE_ID, "eval@sazverse.dev"))
    part_hdr = _hdr(_token(P1_PROFILE_ID, "p1@sazverse.dev"))

    # Configure start/end window & start from draft
    store["hackathons"][0]["status"] = "draft"
    store["hackathons"][0]["registration_start"] = "2026-01-01T00:00:00Z"
    store["hackathons"][0]["registration_end"] = "2026-12-31T23:59:59Z"

    # Snapshot existing records to confirm zero side-effects
    teams_before = [dict(t) for t in store["teams"]]
    projects_before = [dict(p) for p in store["projects"]]
    subs_before = [dict(s) for s in store["project_submissions"]]
    evals_before = [dict(e) for e in store["evaluations"]]
    rankings_before = [dict(r) for r in store["rankings"]]

    # Dashboard includes hackathon ID, status, and registration dates
    dash = client.get("/api/admin/dashboard", headers=admin_hdr)
    assert dash.status_code == 200
    event_cfg = dash.json()["settings"]["eventConfiguration"]
    assert event_cfg["id"] == HACKATHON_ID
    assert event_cfg["hackathonId"] == HACKATHON_ID
    assert event_cfg["status"] == "draft"
    assert event_cfg["registrationStart"] == "2026-01-01T00:00:00Z"
    assert event_cfg["registrationEnd"] == "2026-12-31T23:59:59Z"
    assert event_cfg["maxTeamSize"] == 2

    url = f"/api/admin/hackathons/{HACKATHON_ID}/registration-status"

    # Non-admin & unauthenticated requests denied
    assert client.get(url).status_code == 401
    assert client.patch(url, json={"status": "registration_open"}).status_code == 401
    for non_admin_hdr in (part_hdr, eval_hdr):
        assert client.get(url, headers=non_admin_hdr).status_code == 403
        assert (
            client.patch(url, headers=non_admin_hdr, json={"status": "registration_open"}).status_code
            == 403
        )
    assert store["hackathons"][0]["status"] == "draft"

    # Invalid statuses & extra config fields rejected (422)
    for bad_payload in (
        {"status": "in_progress"},
        {"status": "completed"},
        {"status": "open"},
        {"status": ""},
        {"status": "registration_open", "max_team_size": 5},
        {"status": "registration_open", "registration_end": "2027-01-01T00:00:00Z"},
    ):
        assert client.patch(url, headers=admin_hdr, json=bad_payload).status_code == 422
    assert store["hackathons"][0]["max_team_size"] == 2
    assert store["hackathons"][0]["status"] == "draft"

    # Unknown hackathon returns 404
    assert (
        client.patch(
            "/api/admin/hackathons/00000000-0000-0000-0000-000000000000/registration-status",
            headers=admin_hdr,
            json={"status": "registration_open"},
        ).status_code
        == 404
    )

    # Admin opens registration (draft -> registration_open)
    opened = client.patch(url, headers=admin_hdr, json={"status": "registration_open"})
    assert opened.status_code == 200
    opened_body = opened.json()
    assert opened_body["id"] == HACKATHON_ID
    assert opened_body["status"] == "registration_open"
    assert opened_body["maxTeamSize"] == 2
    assert opened_body["registrationStart"] == "2026-01-01T00:00:00Z"
    assert opened_body["registrationEnd"] == "2026-12-31T23:59:59Z"
    assert opened_body["updatedAt"]

    # Admin closes registration (registration_open -> registration_closed)
    closed = client.patch(url, headers=admin_hdr, json={"status": "registration_closed"})
    assert closed.status_code == 200
    assert closed.json()["status"] == "registration_closed"
    assert closed.json()["maxTeamSize"] == 2
    assert closed.json()["registrationStart"] == "2026-01-01T00:00:00Z"
    assert closed.json()["registrationEnd"] == "2026-12-31T23:59:59Z"

    # Existing records, rubric status, and max_team_size untouched
    assert store["teams"] == teams_before
    assert store["projects"] == projects_before
    assert store["project_submissions"] == subs_before
    assert store["evaluations"] == evals_before
    assert store["rankings"] == rankings_before
    assert store["rubric_versions"][0]["approval_status"] == "proposed"
    assert store["hackathons"][0]["max_team_size"] == 2

    # Admin can revert to draft
    draft_resp = client.patch(url, headers=admin_hdr, json={"status": "draft"})
    assert draft_resp.status_code == 200
    assert draft_resp.json()["status"] == "draft"

    # GET returns current status & dates
    get_resp = client.get(url, headers=admin_hdr)
    assert get_resp.status_code == 200
    assert get_resp.json()["status"] == "draft"

    # Legacy mode returns clean 503 for hackathon registration control
    legacy_settings = Settings(
        environment="development",
        jwt_secret_key="legacy-test-secret-32chars-minimum!!",
        auth_mode="legacy",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-service-role-key-for-tests",
    )
    app.dependency_overrides[get_settings] = lambda: legacy_settings
    legacy_tok = jwt.encode(
        {
            "sub": ADMIN_ID,
            "email": "admin@sazverse.dev",
            "role": "admin",
            "exp": int(time.time()) + 3600,
        },
        legacy_settings.jwt_secret_key,
        algorithm="HS256",
    )
    store["users"] = [
        {
            "id": ADMIN_ID,
            "email": "admin@sazverse.dev",
            "full_name": "Admin Chief",
            "role": "admin",
        }
    ]
    try:
        with (
            patch("app.core.auth.get_settings", return_value=legacy_settings),
            patch("app.core.auth.get_supabase_client", return_value=fake_sb),
        ):
            assert client.get(url, headers=_hdr(legacy_tok)).status_code == 503
            assert (
                client.patch(
                    url, headers=_hdr(legacy_tok), json={"status": "registration_open"}
                ).status_code
                == 503
            )
    finally:
        app.dependency_overrides[get_settings] = _make_settings


def test_admin_evaluator_access_control_and_readback(env) -> None:
    client, store, fake_sb = env
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))
    eval_hdr = _hdr(_token(EVAL_PROFILE_ID, "eval@sazverse.dev"))
    part_hdr = _hdr(_token(P1_PROFILE_ID, "p1@sazverse.dev"))

    class _FakeAuthAdmin:
        def get_user_by_id(self, uid: str):
            if uid == EVAL_PROFILE_ID:
                return SimpleNamespace(user=SimpleNamespace(id=uid, email="eval@sazverse.dev"))
            return SimpleNamespace(user=None)

    fake_sb.auth = SimpleNamespace(admin=_FakeAuthAdmin())

    dash = client.get("/api/admin/dashboard", headers=admin_hdr)
    assert dash.status_code == 200
    ev_acct = dash.json()["evaluator"]["account"]
    assert ev_acct["id"] == EVAL_ID
    assert ev_acct["profileId"] == EVAL_PROFILE_ID
    assert ev_acct["email"] == "eval@sazverse.dev"
    assert ev_acct["status"] == "Active"
    assert ev_acct["accountStatus"] == "active"

    assignments_before = [dict(a) for a in store["evaluator_assignments"]]
    evals_before = [dict(e) for e in store["evaluations"]]

    url = f"/api/admin/evaluators/{EVAL_ID}/access"
    assert client.patch(url, json={"status": "disabled"}).status_code == 401
    assert client.patch(url, headers=part_hdr, json={"status": "disabled"}).status_code == 403
    assert client.patch(url, headers=eval_hdr, json={"status": "disabled"}).status_code == 403
    assert client.patch(url, headers=admin_hdr, json={"status": "invalid"}).status_code == 422
    assert (
        client.patch(
            "/api/admin/evaluators/00000000-0000-0000-0000-000000000000/access",
            headers=admin_hdr,
            json={"status": "disabled"},
        ).status_code
        == 404
    )

    disabled = client.patch(url, headers=admin_hdr, json={"status": "disabled"})
    assert disabled.status_code == 200
    assert disabled.json()["accountStatus"] == "disabled"
    assert disabled.json()["status"] == "Disabled"
    assert disabled.json()["email"] == "eval@sazverse.dev"

    # Assignments and evaluations preserved
    assert store["evaluator_assignments"] == assignments_before
    assert store["evaluations"] == evals_before

    reenabled = client.patch(url, headers=admin_hdr, json={"status": "active"})
    assert reenabled.status_code == 200
    assert reenabled.json()["accountStatus"] == "active"
    assert reenabled.json()["status"] == "Active"
    assert store["evaluator_assignments"] == assignments_before
    assert store["evaluations"] == evals_before
