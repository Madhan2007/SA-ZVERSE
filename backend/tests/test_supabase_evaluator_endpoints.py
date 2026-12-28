"""
Offline tests for all 7 newly implemented Supabase-mode evaluator endpoints:
1. GET /api/evaluator/stage-status
2. GET /api/evaluator/dashboard-summary
3. GET /api/evaluator/teams/{team_id}/evaluation-detail
4. GET /api/evaluator/ranking-history
5. PATCH /api/evaluator/rankings/{team_id}/adjust
6. POST /api/evaluator/rankings/submit
7. GET /api/evaluator/history

Covers RBAC, assignment scoping (evaluator isolation), 8-criterion 100-mark rubric,
finalized evaluation protection, correction request display, manual rank audit trail,
duplicate/invalid submission guards, and real persisted history/filtering.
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

FAKE_SUPABASE_URL = "https://mock-eval.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SB_JWT_SECRET = "supabase-eval-test-hs256-secret-32chars-min!!"

ADMIN_ID = "55555555-5555-5555-5555-555555555555"
EVAL_A_PROFILE = "44444444-4444-4444-4444-444444444441"
EVAL_B_PROFILE = "44444444-4444-4444-4444-444444444442"
EVAL_A_ID = "eeee0000-0000-0000-0000-000000000001"
EVAL_B_ID = "eeee0000-0000-0000-0000-000000000002"
PART_PROFILE = "11111111-1111-1111-1111-111111111111"

HACK_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
DOM_1_ID = "dddd0000-0000-0000-0000-000000000001"
DOM_2_ID = "dddd0000-0000-0000-0000-000000000002"
TEAM_1_ID = "tttt0000-0000-0000-0000-000000000001"
TEAM_2_ID = "tttt0000-0000-0000-0000-000000000002"
TEAM_3_ID = "tttt0000-0000-0000-0000-000000000003"
PROJ_1_ID = "pppp0000-0000-0000-0000-000000000001"
PROJ_2_ID = "pppp0000-0000-0000-0000-000000000002"
PROJ_3_ID = "pppp0000-0000-0000-0000-000000000003"
ASSIGN_1_ID = "aaaa0000-0000-0000-0000-000000000001"
ASSIGN_2_ID = "aaaa0000-0000-0000-0000-000000000002"
ASSIGN_3_ID = "aaaa0000-0000-0000-0000-000000000003"
EVAL_1_ID = "vvvv0000-0000-0000-0000-000000000001"
EVAL_2_ID = "vvvv0000-0000-0000-0000-000000000002"
RUBRIC_ID = "rrrr0000-0000-0000-0000-000000000001"
RANK_1_ID = "kkkk0000-0000-0000-0000-000000000001"
RANK_2_ID = "kkkk0000-0000-0000-0000-000000000002"

CRITERIA = [
    ("crit-1", "Problem Relevance", 10, 1),
    ("crit-2", "Agent Architecture and Design", 15, 2),
    ("crit-3", "Tool Integration and Action", 15, 3),
    ("crit-4", "Testing, Reliability and Responsible AI", 10, 4),
    ("crit-5", "Innovation and Originality", 15, 5),
    ("crit-6", "Reasoning and Decision-Making", 15, 6),
    ("crit-7", "Working Prototype and Demo", 15, 7),
    ("crit-8", "Presentation", 5, 8),
]


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_jwt_audience="authenticated",
        supabase_jwt_secret=FAKE_SB_JWT_SECRET,
        level1_required_finalizations=0,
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
    eval_scores = []
    for cid, _name, max_m, _order in CRITERIA:
        eval_scores.append(
            {"id": f"s1-{cid}", "evaluation_id": EVAL_1_ID, "rubric_version_id": RUBRIC_ID, "criterion_id": cid, "max_marks": max_m, "score": max_m - 1}
        )
        eval_scores.append(
            {"id": f"s2-{cid}", "evaluation_id": EVAL_2_ID, "rubric_version_id": RUBRIC_ID, "criterion_id": cid, "max_marks": max_m, "score": max_m - 2}
        )
    return {
        "profiles": [
            {"id": ADMIN_ID, "full_name": "Admin Chief", "account_status": "active"},
            {"id": EVAL_A_PROFILE, "full_name": "Evaluator Alpha", "account_status": "active"},
            {"id": EVAL_B_PROFILE, "full_name": "Evaluator Beta", "account_status": "active"},
            {"id": PART_PROFILE, "full_name": "Participant One", "account_status": "active"},
        ],
        "user_roles": [
            {"user_id": ADMIN_ID, "role": "admin"},
            {"user_id": EVAL_A_PROFILE, "role": "evaluator"},
            {"user_id": EVAL_B_PROFILE, "role": "evaluator"},
            {"user_id": PART_PROFILE, "role": "participant"},
        ],
        "evaluators": [
            {"id": EVAL_A_ID, "profile_id": EVAL_A_PROFILE, "designation": "Lead", "organization": "SA"},
            {"id": EVAL_B_ID, "profile_id": EVAL_B_PROFILE, "designation": "Peer", "organization": "SA"},
        ],
        "hackathons": [
            {"id": HACK_ID, "hackathon_name": "SA-ZVERSE-AI 2026", "status": "registration_open", "max_team_size": 2}
        ],
        "domains": [
            {"id": DOM_1_ID, "name": "Healthcare & Life Sciences", "is_active": True},
            {"id": DOM_2_ID, "name": "Cybersecurity & Digital Safety", "is_active": True},
        ],
        "teams": [
            {"id": TEAM_1_ID, "team_name": "Alpha Agents", "college_name": "C1", "department": "CSE"},
            {"id": TEAM_2_ID, "team_name": "Beta Bots", "college_name": "C2", "department": "AIML"},
            {"id": TEAM_3_ID, "team_name": "Gamma Guard", "college_name": "C3", "department": "IT"},
        ],
        "team_members": [
            {"team_id": TEAM_1_ID, "participant_id": "p1", "member_role": "leader"},
            {"team_id": TEAM_2_ID, "participant_id": "p2", "member_role": "leader"},
            {"team_id": TEAM_3_ID, "participant_id": "p3", "member_role": "leader"},
        ],
        "projects": [
            {"id": PROJ_1_ID, "team_id": TEAM_1_ID, "hackathon_id": HACK_ID, "domain_id": DOM_1_ID, "project_title": "Triage AI", "created_at": "2026-01-01T00:00:00Z"},
            {"id": PROJ_2_ID, "team_id": TEAM_2_ID, "hackathon_id": HACK_ID, "domain_id": DOM_1_ID, "project_title": "MediBot", "created_at": "2026-01-02T00:00:00Z"},
            {"id": PROJ_3_ID, "team_id": TEAM_3_ID, "hackathon_id": HACK_ID, "domain_id": DOM_2_ID, "project_title": "Shield AI", "created_at": "2026-01-03T00:00:00Z"},
        ],
        "project_submissions": [
            {"id": "sub-1", "project_id": PROJ_1_ID, "submission_status": "submitted", "submitted_at": "2026-01-01T01:00:00Z"},
            {"id": "sub-2", "project_id": PROJ_2_ID, "submission_status": "submitted", "submitted_at": "2026-01-02T01:00:00Z"},
            {"id": "sub-3", "project_id": PROJ_3_ID, "submission_status": "submitted", "submitted_at": "2026-01-03T01:00:00Z"},
        ],
        "project_documents": [],
        "project_links": [],
        "rubric_versions": [
            {"id": RUBRIC_ID, "version_number": 1, "rubric_name": "SA-ZVERSE-AI Rubric", "approval_status": "proposed"}
        ],
        "evaluation_criteria": [
            {"id": cid, "rubric_version_id": RUBRIC_ID, "criterion_name": name, "max_marks": max_m, "display_order": order}
            for cid, name, max_m, order in CRITERIA
        ],
        "evaluator_assignments": [
            {"id": ASSIGN_1_ID, "evaluator_id": EVAL_A_ID, "project_id": PROJ_1_ID, "evaluation_level": "L1", "assignment_status": "completed"},
            {"id": ASSIGN_2_ID, "evaluator_id": EVAL_A_ID, "project_id": PROJ_2_ID, "evaluation_level": "L1", "assignment_status": "completed"},
            {"id": ASSIGN_3_ID, "evaluator_id": EVAL_B_ID, "project_id": PROJ_3_ID, "evaluation_level": "L1", "assignment_status": "assigned"},
        ],
        "evaluations": [
            {"id": EVAL_1_ID, "assignment_id": ASSIGN_1_ID, "rubric_version_id": RUBRIC_ID, "evaluation_status": "finalized", "total_score": 92.0, "finalized_at": "2026-01-05T00:00:00Z", "updated_at": "2026-01-05T00:00:00Z"},
            {"id": EVAL_2_ID, "assignment_id": ASSIGN_2_ID, "rubric_version_id": RUBRIC_ID, "evaluation_status": "finalized", "total_score": 84.0, "finalized_at": "2026-01-06T00:00:00Z", "updated_at": "2026-01-06T00:00:00Z"},
        ],
        "evaluation_scores": eval_scores,
        "evaluation_comments": [
            {"id": "cm-1", "evaluation_id": EVAL_1_ID, "comment_text": "Strong architecture.", "created_at": "2026-01-05T00:00:00Z"}
        ],
        "evaluation_correction_requests": [],
        "rankings": [
            {"id": RANK_1_ID, "hackathon_id": HACK_ID, "project_id": PROJ_1_ID, "evaluation_id": EVAL_1_ID, "rank_position": 1, "final_rank": None, "total_score": 92.0, "score_15_marks": 56, "score_10_marks": 18, "presentation_score": 4, "manual_adjustment_reason": None, "submitted_to_admin": False, "submission_note": None, "updated_at": "2026-01-06T01:00:00Z"},
            {"id": RANK_2_ID, "hackathon_id": HACK_ID, "project_id": PROJ_2_ID, "evaluation_id": EVAL_2_ID, "rank_position": 2, "final_rank": None, "total_score": 84.0, "score_15_marks": 52, "score_10_marks": 16, "presentation_score": 3, "manual_adjustment_reason": None, "submitted_to_admin": False, "submission_note": None, "updated_at": "2026-01-06T01:00:00Z"},
        ],
        "ranking_audit_history": [
            {"id": "aud-init-1", "ranking_id": RANK_1_ID, "project_id": PROJ_1_ID, "action": "generated", "actor_id": ADMIN_ID, "previous_rank": None, "new_rank": 1, "reason": "Initial L1 ranking generated", "created_at": "2026-01-06T01:00:00Z"},
            {"id": "aud-other-3", "ranking_id": "other-r", "project_id": PROJ_3_ID, "action": "generated", "actor_id": ADMIN_ID, "previous_rank": None, "new_rank": 1, "reason": "Other evaluator team event", "created_at": "2026-01-06T02:00:00Z"},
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
        patch("app.routers.evaluator.get_supabase_client", return_value=fake_sb),
    ):
        yield TestClient(app), store
    app.dependency_overrides.clear()


def test_stage_status_dashboard_summary_and_assignment_scoping(env) -> None:
    client, _ = env
    eval_a_hdr = _hdr(_token(EVAL_A_PROFILE, "ea@sazverse.dev"))
    eval_b_hdr = _hdr(_token(EVAL_B_PROFILE, "eb@sazverse.dev"))
    part_hdr = _hdr(_token(PART_PROFILE, "p@sazverse.dev"))

    assert client.get("/api/evaluator/stage-status").status_code == 401
    assert client.get("/api/evaluator/stage-status", headers=part_hdr).status_code == 403
    assert client.get("/api/evaluator/dashboard-summary", headers=part_hdr).status_code == 403

    # Evaluator A has 2 assigned submitted projects, both finalized -> L2 unlocked
    stage_a = client.get("/api/evaluator/stage-status", headers=eval_a_hdr)
    assert stage_a.status_code == 200
    assert stage_a.json()["submittedCount"] == 2
    assert stage_a.json()["finalizedCount"] == 2
    assert stage_a.json()["level2Unlocked"] is True
    assert stage_a.json()["rankingSubmissionStatus"] == "NOT_SUBMITTED"

    summary_a = client.get("/api/evaluator/dashboard-summary", headers=eval_a_hdr)
    assert summary_a.status_code == 200
    assert summary_a.json()["totalRegisteredTeams"] == 2
    assert summary_a.json()["completedLevel1Evaluations"] == 2
    assert summary_a.json()["pendingLevel1Evaluations"] == 0
    assert summary_a.json()["level2Status"]["unlocked"] is True

    # Evaluator B has 1 assigned project, 0 finalized -> L2 locked
    stage_b = client.get("/api/evaluator/stage-status", headers=eval_b_hdr)
    assert stage_b.status_code == 200
    assert stage_b.json()["submittedCount"] == 1
    assert stage_b.json()["finalizedCount"] == 0
    assert stage_b.json()["level2Unlocked"] is False


def test_evaluation_detail_history_and_cross_evaluator_isolation(env) -> None:
    client, store = env
    eval_a_hdr = _hdr(_token(EVAL_A_PROFILE, "ea@sazverse.dev"))
    eval_b_hdr = _hdr(_token(EVAL_B_PROFILE, "eb@sazverse.dev"))
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))

    # Evaluator A CANNOT access Evaluator B's team (TEAM_3_ID)
    assert (
        client.get(f"/api/evaluator/teams/{TEAM_3_ID}/evaluation-detail", headers=eval_a_hdr).status_code
        == 403
    )
    assert (
        client.get(f"/api/evaluator/ranking-history?teamId={TEAM_3_ID}", headers=eval_a_hdr).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/evaluator/rankings/{TEAM_3_ID}/adjust",
            headers=eval_a_hdr,
            json={"updatedRank": 1, "reason": "Unauthorized rank adjustment attempt."},
        ).status_code
        == 403
    )

    # Evaluation detail contract matches EvaluationHistory.jsx
    detail = client.get(f"/api/evaluator/teams/{TEAM_1_ID}/evaluation-detail", headers=eval_a_hdr)
    assert detail.status_code == 200
    body = detail.json()
    assert body["team"]["id"] == TEAM_1_ID
    assert body["team"]["project"]["title"] == "Triage AI"
    assert body["rubric"]["totalMarks"] == 100
    assert len(body["rubric"]["criteria"]) == 8
    assert body["evaluation"]["evaluatorName"] == "Evaluator Alpha"
    assert body["evaluation"]["comments"] == "Strong architecture."
    assert body["evaluation"]["scores"]["problem_relevance"] == 9.0
    assert body["ranking"]["finalRank"] == 1
    assert len(body["rankingAudit"]) == 1
    assert body["rankingAudit"][0]["action"] == "GENERATED"
    assert body["submission"] is None

    # Ranking history strictly excludes TEAM_3_ID for Evaluator A; Admin sees both
    rh_a = client.get("/api/evaluator/ranking-history", headers=eval_a_hdr).json()
    assert [e["id"] for e in rh_a] == ["aud-init-1"]
    rh_admin = client.get("/api/evaluator/ranking-history", headers=admin_hdr).json()
    assert len(rh_admin) == 2

    # History endpoint scopes properly & supports filters
    hist_a = client.get("/api/evaluator/history", headers=eval_a_hdr).json()
    assert hist_a["total"] == 2
    assert all(i["teamId"] != TEAM_3_ID for i in hist_a["items"])
    hist_search = client.get("/api/evaluator/history?search=MediBot", headers=eval_a_hdr).json()
    assert [i["teamId"] for i in hist_search["items"]] == [TEAM_2_ID]
    hist_b = client.get("/api/evaluator/history?evaluationStatus=PENDING", headers=eval_b_hdr).json()
    assert [i["teamId"] for i in hist_b["items"]] == [TEAM_3_ID]

    # Pending correction request shows CORRECTION_REQUESTED without mutating finalized evaluation
    store["evaluation_correction_requests"].append(
        {"id": "cr-1", "evaluation_id": EVAL_1_ID, "requested_by": EVAL_A_PROFILE, "reason": "Typo fix", "status": "pending"}
    )
    detail_corr = client.get(f"/api/evaluator/teams/{TEAM_1_ID}/evaluation-detail", headers=eval_a_hdr)
    assert detail_corr.json()["evaluation"]["status"] == "CORRECTION_REQUESTED"
    assert store["evaluations"][0]["evaluation_status"] == "finalized"


def test_adjust_and_submit_rankings_preserve_scores_log_audit_and_block_duplicates(env) -> None:
    client, store = env
    eval_a_hdr = _hdr(_token(EVAL_A_PROFILE, "ea@sazverse.dev"))
    eval_b_hdr = _hdr(_token(EVAL_B_PROFILE, "eb@sazverse.dev"))

    # Reason shorter than 10 chars rejected (422)
    assert (
        client.patch(
            f"/api/evaluator/rankings/{TEAM_2_ID}/adjust",
            headers=eval_a_hdr,
            json={"updatedRank": 1, "reason": "short"},
        ).status_code
        == 422
    )

    # Evaluator B cannot submit while Level 2 is locked (403)
    assert (
        client.post(
            "/api/evaluator/rankings/submit",
            headers=eval_b_hdr,
            json={"note": "Premature submission attempt"},
        ).status_code
        == 403
    )

    # Adjust TEAM_2_ID from #2 -> #1 preserves provisional rank_position & total_score, writes audit
    adj = client.patch(
        f"/api/evaluator/rankings/{TEAM_2_ID}/adjust",
        headers=eval_a_hdr,
        json={"updatedRank": 1, "reason": "Tie-break validated by live demo reliability."},
    )
    assert adj.status_code == 200
    adj_body = adj.json()
    team2_row = next(r for r in adj_body["rows"] if r["teamId"] == TEAM_2_ID)
    assert team2_row["provisionalRank"] == 2
    assert team2_row["rankPosition"] == 2
    assert team2_row["finalRank"] == 1
    assert team2_row["level1TotalMarks"] == 84.0
    assert team2_row["totalScore"] == 84.0
    assert team2_row["domain"] == "Healthcare & Life Sciences"
    assert team2_row["submittedToAdmin"] is False
    assert team2_row["manualAdjustmentReason"] == "Tie-break validated by live demo reliability."
    assert team2_row["manualAdjustment"] is not None
    assert team2_row["manualAdjustment"]["teamId"] == TEAM_2_ID
    assert team2_row["manualAdjustment"]["previousRank"] == 2
    assert team2_row["manualAdjustment"]["updatedRank"] == 1
    assert team2_row["manualAdjustment"]["reason"] == "Tie-break validated by live demo reliability."
    assert team2_row["manualAdjustment"]["timestamp"]
    assert team2_row["rankingStatus"] == "MANUALLY_ADJUSTED"
    assert any(
        e["action"] == "MANUAL_RANK_ADJUSTMENT" and e["fromRank"] == 2 and e["toRank"] == 1
        for e in adj_body["auditHistory"]
    )
    assert store["rankings"][1]["rank_position"] == 2
    assert store["rankings"][1]["total_score"] == 84.0

    # Submit rankings to Admin succeeds (200) and locks further adjustments & duplicate submits (409)
    sub = client.post(
        "/api/evaluator/rankings/submit",
        headers=eval_a_hdr,
        json={"note": "Finalized L2 provisional ranking sheet."},
    )
    assert sub.status_code == 200
    assert sub.json()["status"] == "SUBMITTED_TO_ADMIN"
    assert store["rankings"][0]["submitted_to_admin"] is True
    assert store["rankings"][1]["submitted_to_admin"] is True
    assert store["rankings"][1]["manual_adjustment_reason"] == "Tie-break validated by live demo reliability."

    assert (
        client.post(
            "/api/evaluator/rankings/submit",
            headers=eval_a_hdr,
            json={"note": "Duplicate submit attempt."},
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/evaluator/rankings/{TEAM_1_ID}/adjust",
            headers=eval_a_hdr,
            json={"updatedRank": 2, "reason": "Post-submission edit should be blocked."},
        ).status_code
        == 409
    )

    # Incomplete/empty rankings submission rejected with 409
    store["rankings"] = []
    assert (
        client.post(
            "/api/evaluator/rankings/submit",
            headers=eval_a_hdr,
            json={"note": "Submitting with no rankings."},
        ).status_code
        == 409
    )


def test_teams_and_rankings_ui_contracts_and_isolation(env) -> None:
    client, store = env
    eval_a_hdr = _hdr(_token(EVAL_A_PROFILE, "ea@sazverse.dev"))
    eval_b_hdr = _hdr(_token(EVAL_B_PROFILE, "eb@sazverse.dev"))
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))
    part_hdr = _hdr(_token(PART_PROFILE, "p@sazverse.dev"))

    # Add a ranking for TEAM_3_ID (Evaluator B) so cross-evaluator isolation is non-vacuous
    store["rankings"].append(
        {
            "id": "kkkk0000-0000-0000-0000-000000000003",
            "hackathon_id": HACK_ID,
            "project_id": PROJ_3_ID,
            "evaluation_id": "vvvv0000-0000-0000-0000-000000000003",
            "rank_position": 1,
            "final_rank": None,
            "total_score": 77.0,
            "score_15_marks": 45,
            "score_10_marks": 15,
            "presentation_score": 4,
            "manual_adjustment_reason": None,
            "submitted_to_admin": False,
            "submission_note": None,
            "updated_at": "2026-01-06T02:00:00Z",
        }
    )

    # RBAC checks
    assert client.get("/api/evaluator/teams").status_code == 401
    assert client.get("/api/evaluator/teams", headers=part_hdr).status_code == 403
    assert client.get("/api/evaluator/rankings").status_code == 401
    assert client.get("/api/evaluator/rankings", headers=part_hdr).status_code == 403

    # --- Issue 1: GET /api/evaluator/teams matches TeamTable.jsx & Level2Ranking.jsx ---
    teams_a = client.get("/api/evaluator/teams", headers=eval_a_hdr)
    assert teams_a.status_code == 200
    body_a = teams_a.json()
    assert body_a["total"] == 2
    assert {item["id"] for item in body_a["items"]} == {TEAM_1_ID, TEAM_2_ID}
    assert all(item["id"] != TEAM_3_ID for item in body_a["items"])

    t1 = next(item for item in body_a["items"] if item["id"] == TEAM_1_ID)
    for key in (
        "id",
        "name",
        "college",
        "submissionStatus",
        "level1Status",
        "level1TotalMarks",
        "project",
        "teamId",
        "teamName",
        "collegeName",
        "memberCount",
        "maxTeamSize",
    ):
        assert key in t1
    assert t1["id"] == TEAM_1_ID
    assert t1["teamId"] == TEAM_1_ID
    assert t1["name"] == "Alpha Agents"
    assert t1["teamName"] == "Alpha Agents"
    assert t1["college"] == "C1"
    assert t1["submissionStatus"] == "SUBMITTED"
    assert t1["level1Status"] == "FINALIZED"
    assert t1["level1TotalMarks"] == 92.0
    assert t1["project"]["title"] == "Triage AI"
    assert t1["project"]["projectTitle"] == "Triage AI"
    assert t1["project"]["domain"] == "Healthcare & Life Sciences"

    # Pagination, filtering, and sorting work on UI keys
    page1 = client.get("/api/evaluator/teams?page=1&pageSize=1&sort=id", headers=eval_a_hdr).json()
    page2 = client.get("/api/evaluator/teams?page=2&pageSize=1&sort=id", headers=eval_a_hdr).json()
    assert page1["total"] == 2
    assert [i["id"] for i in page1["items"]] == [TEAM_1_ID]
    assert [i["id"] for i in page2["items"]] == [TEAM_2_ID]
    dom_filtered = client.get(
        "/api/evaluator/teams?domain=Healthcare%20%26%20Life%20Sciences&evaluationStatus=FINALIZED",
        headers=eval_a_hdr,
    ).json()
    assert dom_filtered["total"] == 2
    assert (
        client.get("/api/evaluator/teams?status=NOT_SUBMITTED", headers=eval_a_hdr).json()["total"]
        == 0
    )

    # Evaluator B sees only TEAM_3_ID, and it appears in Level2Ranking.jsx pendingTeams filter
    teams_b = client.get("/api/evaluator/teams", headers=eval_b_hdr).json()
    assert [i["id"] for i in teams_b["items"]] == [TEAM_3_ID]
    pending_b = [
        t
        for t in teams_b["items"]
        if t["submissionStatus"] == "SUBMITTED" and t["level1Status"] != "FINALIZED"
    ]
    assert [i["id"] for i in pending_b] == [TEAM_3_ID]
    assert teams_b["items"][0]["level1Status"] == "PENDING"
    assert teams_b["items"][0]["project"]["domain"] == "Cybersecurity & Digital Safety"

    # Draft submission is NOT treated as submitted for TeamTable or Level2Ranking pendingTeams
    store["project_submissions"][2]["submission_status"] = "draft"
    teams_b_draft = client.get("/api/evaluator/teams", headers=eval_b_hdr).json()
    assert teams_b_draft["items"][0]["submissionStatus"] == "NOT_SUBMITTED"
    assert teams_b_draft["items"][0]["level1Status"] == "NOT_SUBMITTED"
    assert (
        client.get(
            "/api/evaluator/teams?domain=Cybersecurity%20%26%20Digital%20Safety",
            headers=admin_hdr,
        ).json()["items"][0]["id"]
        == TEAM_3_ID
    )
    store["project_submissions"][2]["submission_status"] = "submitted"

    # Admin sees all 3 teams; unassigned evaluator cannot open TEAM_3_ID project
    assert client.get("/api/evaluator/teams", headers=admin_hdr).json()["total"] == 3
    assert (
        client.get(f"/api/evaluator/teams/{TEAM_3_ID}/project", headers=eval_a_hdr).status_code
        == 403
    )

    # --- Issue 2: GET /api/evaluator/rankings matches Level2Ranking.jsx & RankingTable.jsx ---
    rank_a_resp = client.get("/api/evaluator/rankings", headers=eval_a_hdr)
    assert rank_a_resp.status_code == 200
    rank_a = rank_a_resp.json()
    for top_key in (
        "stage",
        "tieBreakRules",
        "rows",
        "auditHistory",
        "submission",
        "canPublishOfficialResults",
        "total",
        "evaluationLevels",
    ):
        assert top_key in rank_a
    assert rank_a["stage"]["level2Unlocked"] is True
    assert rank_a["stage"]["rankingSubmissionStatus"] == "NOT_SUBMITTED"
    assert len(rank_a["tieBreakRules"]) == 5
    assert rank_a["canPublishOfficialResults"] is False
    assert rank_a["submission"] is None
    assert {r["teamId"] for r in rank_a["rows"]} == {TEAM_1_ID, TEAM_2_ID}
    assert all(e["projectId"] != PROJ_3_ID for e in rank_a["auditHistory"])

    r1 = next(r for r in rank_a["rows"] if r["teamId"] == TEAM_1_ID)
    for row_key in (
        "teamId",
        "teamName",
        "projectTitle",
        "domain",
        "level1TotalMarks",
        "provisionalRank",
        "finalRank",
        "rankingStatus",
        "manualAdjustment",
        "totalScore",
        "rankPosition",
        "submittedToAdmin",
        "manualAdjustmentReason",
    ):
        assert row_key in r1
    assert r1["domain"] == "Healthcare & Life Sciences"
    assert r1["level1TotalMarks"] == 92.0
    assert r1["totalScore"] == 92.0
    assert r1["provisionalRank"] == 1
    assert r1["rankPosition"] == 1
    assert r1["finalRank"] == 1
    assert r1["dbFinalRank"] is None
    assert r1["rankingStatus"] == "PROVISIONAL"
    assert r1["submittedToAdmin"] is False
    assert r1["manualAdjustment"] is None
    assert r1["manualAdjustmentReason"] is None

    # Evaluator B sees locked stage and only own ranking row (no leakage from Evaluator A)
    rank_b = client.get("/api/evaluator/rankings", headers=eval_b_hdr).json()
    assert rank_b["stage"]["level2Unlocked"] is False
    assert [r["teamId"] for r in rank_b["rows"]] == [TEAM_3_ID]

    # Admin sees all 3 rankings & both audit entries
    rank_admin = client.get("/api/evaluator/rankings", headers=admin_hdr).json()
    assert len(rank_admin["rows"]) == 3
    assert len(rank_admin["auditHistory"]) == 2

    # Adjust + submit round-trip matches GET /api/evaluator/rankings row contract & audit action
    adj_resp = client.patch(
        f"/api/evaluator/rankings/{TEAM_2_ID}/adjust",
        headers=eval_a_hdr,
        json={"updatedRank": 1, "reason": "Confirmed demo stability during live Q&A."},
    )
    assert adj_resp.status_code == 200
    adj_row = next(r for r in adj_resp.json()["rows"] if r["teamId"] == TEAM_2_ID)
    get_after_adj = client.get("/api/evaluator/rankings", headers=eval_a_hdr).json()
    get_row = next(r for r in get_after_adj["rows"] if r["teamId"] == TEAM_2_ID)
    assert adj_row == get_row
    assert get_row["rankingStatus"] == "MANUALLY_ADJUSTED"
    assert get_row["dbFinalRank"] == 1
    assert get_row["manualAdjustment"]["previousRank"] == 2
    assert get_row["manualAdjustment"]["updatedRank"] == 1
    assert get_row["manualAdjustmentReason"] == "Confirmed demo stability during live Q&A."
    assert (
        sum(
            1
            for e in get_after_adj["auditHistory"]
            if e["action"] == "MANUAL_RANK_ADJUSTMENT"
        )
        == 1
    )

    sub_resp = client.post(
        "/api/evaluator/rankings/submit",
        headers=eval_a_hdr,
        json={"note": "Ready for admin review."},
    )
    assert sub_resp.status_code == 200
    get_after_sub = client.get("/api/evaluator/rankings", headers=eval_a_hdr).json()
    assert get_after_sub["submission"]["status"] == "SUBMITTED_TO_ADMIN"
    assert get_after_sub["submission"]["note"] == "Ready for admin review."
    assert get_after_sub["stage"]["rankingSubmissionStatus"] == "SUBMITTED_TO_ADMIN"
    assert all(
        r["rankingStatus"] == "SUBMITTED_TO_ADMIN" and r["submittedToAdmin"] is True
        for r in get_after_sub["rows"]
    )

    # Unmodified rubric & max_team_size safety invariants
    assert store["rubric_versions"][0]["approval_status"] == "proposed"
    assert store["hackathons"][0]["max_team_size"] == 2


def test_evaluator_generate_rankings_authorization_and_protections(env) -> None:
    client, store = env
    eval_tok = _token(EVAL_A_PROFILE, "ea@sazverse.dev")
    eval_hdr = _hdr(eval_tok)
    part_hdr = _hdr(_token(PART_PROFILE, "p@sazverse.dev"))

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

    # 1. Unauthenticated -> 401
    assert client.post("/api/evaluator/rankings/generate").status_code == 401

    # 2. Participant -> 403
    assert client.post("/api/evaluator/rankings/generate", headers=part_hdr).status_code == 403

    # 3. Assigned evaluator with unlocked L2 -> 200 & passes verified JWT
    ok_rpc = _FakeRpcClient()
    with patch(
        "app.routers.evaluator.get_user_scoped_supabase_client", return_value=ok_rpc
    ) as mock_scoped:
        ok_resp = client.post(
            f"/api/evaluator/rankings/generate?hackathonId={HACK_ID}",
            headers=eval_hdr,
        )
    mock_scoped.assert_called_once_with(eval_tok)
    assert ok_resp.status_code == 200
    assert ok_rpc.calls == [("generate_l1_rankings", {"target_hackathon_id": HACK_ID})]
    assert ok_resp.json()["stage"]["level2Unlocked"] is True

    # 4. RPC permission error -> 403
    denied_rpc = _FakeRpcClient(
        _FakeRpcError(
            "42501",
            "Only admins or evaluators assigned to this hackathon can generate rankings.",
        )
    )
    with patch("app.routers.evaluator.get_user_scoped_supabase_client", return_value=denied_rpc):
        denied_resp = client.post(
            f"/api/evaluator/rankings/generate?hackathonId={HACK_ID}",
            headers=eval_hdr,
        )
    assert denied_resp.status_code == 403

    # 5. Submitted rankings -> 409 (blocked BEFORE calling RPC)
    store["rankings"][0]["submitted_to_admin"] = True
    blocked_rpc = _FakeRpcClient()
    with patch("app.routers.evaluator.get_user_scoped_supabase_client", return_value=blocked_rpc):
        sub_resp = client.post(
            f"/api/evaluator/rankings/generate?hackathonId={HACK_ID}",
            headers=eval_hdr,
        )
    assert sub_resp.status_code == 409
    assert blocked_rpc.calls == []
    store["rankings"][0]["submitted_to_admin"] = False

    # 6. Legacy mode -> 503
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
            "sub": EVAL_A_PROFILE,
            "email": "ea@sazverse.dev",
            "role": "evaluator",
            "exp": int(time.time()) + 3600,
        },
        legacy_settings.jwt_secret_key,
        algorithm="HS256",
    )
    try:
        with (
            patch("app.core.auth.get_settings", return_value=legacy_settings),
            patch(
                "app.core.auth.get_supabase_client",
                return_value=_FakeSupabase(
                    {
                        "users": [
                            {
                                "id": EVAL_A_PROFILE,
                                "email": "ea@sazverse.dev",
                                "full_name": "Eval A",
                                "role": "evaluator",
                            }
                        ]
                    }
                ),
            ),
        ):
            assert (
                client.post(
                    "/api/evaluator/rankings/generate",
                    headers=_hdr(legacy_tok),
                ).status_code
                == 503
            )
    finally:
        app.dependency_overrides[get_settings] = _make_settings
