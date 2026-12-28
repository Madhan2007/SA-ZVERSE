"""
Offline tests for `app/services/teammate_adapters.py`, newly confirmed DB enums
(`draft`/`finalized`, `pending`/`approved`/`rejected`, `L1`/`L2`), pending
correction-request locks, and confirmed-only admin read endpoints
(`/api/admin/supabase/teams`, `/api/admin/supabase/rankings`).

Zero live Supabase connections, zero SQL execution, zero invented columns.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.authorization import assert_can_modify_evaluation
from app.core.config import Settings, get_settings
from app.main import app
from app.repositories.teammate_schema import (
    TeammateDatabase,
    map_db_level_to_ui,
    map_ui_level_to_db,
    validate_correction_request_status,
    validate_evaluation_status,
)
from app.services.teammate_adapters import (
    AdminSupabaseAdapter,
    EvaluatorSupabaseAdapter,
    ParticipantSupabaseAdapter,
)

ADMIN_USER = {"id": "55555555-5555-5555-5555-555555555555", "email": "admin@sazverse.dev", "full_name": "Admin One", "role": "admin", "roles": ["admin"]}
EVAL_A = {"id": "44444444-4444-4444-4444-444444444444", "email": "evala@sazverse.dev", "full_name": "Evaluator A", "role": "evaluator", "roles": ["evaluator"]}
EVAL_B = {"id": "66666666-6666-6666-6666-666666666666", "email": "evalb@sazverse.dev", "full_name": "Evaluator B", "role": "evaluator", "roles": ["evaluator"]}
PART_1 = {"id": "11111111-1111-1111-1111-111111111111", "email": "p1@sazverse.dev", "full_name": "Participant One", "role": "participant", "roles": ["participant"]}
PART_2 = {"id": "22222222-2222-2222-2222-222222222222", "email": "p2@sazverse.dev", "full_name": "Participant Two", "role": "participant", "roles": ["participant"]}


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
        self._filters: list[tuple[str, object]] = []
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

    def order(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self._op == "select":
            matched = [
                r for r in rows if all(str(r.get(c)) == str(v) for c, v in self._filters)
            ]
            if self._range is not None:
                start, end = self._range
                matched = matched[start : end + 1]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            row = {"id": self._payload.get("id") or "new-id", **self._payload}
            rows.append(row)
            return SimpleNamespace(data=[row])
        if self._op == "update":
            updated = []
            for row in rows:
                if all(str(row.get(c)) == str(v) for c, v in self._filters):
                    row.update(self._payload)
                    updated.append(row)
            return SimpleNamespace(data=updated)
        return SimpleNamespace(data=[])


class _FakeDBClient:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.store, name)


def _sample_store() -> dict[str, list[dict]]:
    return {
        "profiles": [
            {"id": ADMIN_USER["id"], "full_name": "Admin One", "account_status": "active", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"}
        ],
        "user_roles": [
            {"user_id": ADMIN_USER["id"], "role": "admin", "created_at": "2026-01-01T00:00:00Z"}
        ],
        "teams": [
            {"id": "team-1", "team_name": "Alpha Duo", "college_name": "ABC", "department": "CSE", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"},
            {"id": "team-2", "team_name": "Oversized Legacy", "college_name": "XYZ", "department": "ECE", "created_at": "2026-01-02T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z"},
        ],
        "team_members": [
            {"team_id": "team-1", "participant_id": "p-a", "member_role": "leader", "joined_at": "2026-01-01T00:00:00Z"},
            {"team_id": "team-1", "participant_id": "p-b", "member_role": "member", "joined_at": "2026-01-01T00:05:00Z"},
            {"team_id": "team-2", "participant_id": "p-c", "member_role": "leader", "joined_at": "2026-01-02T00:00:00Z"},
            {"team_id": "team-2", "participant_id": "p-d", "member_role": "member", "joined_at": "2026-01-02T00:01:00Z"},
            {"team_id": "team-2", "participant_id": "p-e", "member_role": "member", "joined_at": "2026-01-02T00:02:00Z"},
        ],
        "projects": [
            {
                "id": "proj-1",
                "team_id": "team-1",
                "hackathon_id": "hack-1",
                "project_title": "Smart Triage",
                "description": "Triage agent",
                "problem_statement": "Delays",
                "solution": "Automation",
                "tech_stack": ["FastAPI", "React"],
                "ai_tools": ["LLM"],
                "created_at": "2026-01-01T00:10:00Z",
                "updated_at": "2026-01-01T00:10:00Z",
            }
        ],
        "evaluations": [
            {
                "id": "eval-1",
                "assignment_id": "assign-1",
                "rubric_version_id": "rv-1",
                "evaluation_status": "finalized",
                "total_score": 91.5,
                "finalized_at": "2026-01-03T00:00:00Z",
                "created_at": "2026-01-02T00:00:00Z",
                "updated_at": "2026-01-03T00:00:00Z",
            }
        ],
        "rankings": [
            {
                "id": "rank-1",
                "hackathon_id": "hack-1",
                "project_id": "proj-1",
                "evaluation_id": "eval-1",
                "rank_position": 1,
                "total_score": 91.5,
                "score_15_marks": 14,
                "score_10_marks": 9,
                "presentation_score": 4.5,
                "created_at": "2026-01-03T01:00:00Z",
            }
        ],
    }


def test_confirmed_enum_validators_and_level_mappers() -> None:
    assert map_db_level_to_ui("L1") == "LEVEL_1"
    assert map_db_level_to_ui("L2") == "LEVEL_2"
    assert map_ui_level_to_db("LEVEL_1") == "L1"
    assert map_ui_level_to_db("LEVEL_2") == "L2"
    assert map_ui_level_to_db("l1") == "L1"

    with pytest.raises(ValueError):
        map_db_level_to_ui("L3")
    with pytest.raises(ValueError):
        map_ui_level_to_db("LEVEL_3")

    assert validate_evaluation_status("draft") == "draft"
    assert validate_evaluation_status("finalized") == "finalized"
    # Legacy status 'correction_requested' does NOT exist on teammate evaluations table
    with pytest.raises(ValueError):
        validate_evaluation_status("correction_requested")

    for st in ("pending", "approved", "rejected"):
        assert validate_correction_request_status(st) == st
    with pytest.raises(ValueError):
        validate_correction_request_status("reopened")

    # EvaluationsRepository enforces draft/finalized enum on create & update
    db = TeammateDatabase(_FakeDBClient(_sample_store()))
    with pytest.raises(ValueError):
        db.evaluations.create({"assignment_id": "a2", "evaluation_status": "correction_requested"})
    with pytest.raises(ValueError):
        db.evaluations.update("eval-1", {"evaluation_status": "correction_requested"})
    updated = db.evaluations.update("eval-1", {"evaluation_status": "draft"})
    assert updated["evaluation_status"] == "draft"


def test_pending_correction_request_locks_draft_and_finalized_evaluations() -> None:
    # Even if evaluation_status is 'draft', pending correction request locks edits
    with pytest.raises(HTTPException) as exc:
        assert_can_modify_evaluation(
            EVAL_A,
            assigned_evaluator_user_id=EVAL_A["id"],
            evaluation_status="draft",
            pending_correction_request=True,
        )
    assert exc.value.status_code == 409

    # Explicit admin override unlocks
    assert_can_modify_evaluation(
        ADMIN_USER,
        assigned_evaluator_user_id=EVAL_A["id"],
        evaluation_status="finalized",
        pending_correction_request=True,
        allow_admin_override_lock=True,
    )


def test_participant_and_evaluator_adapters_fail_closed() -> None:
    db = TeammateDatabase(_FakeDBClient(_sample_store()))
    p_adapter = ParticipantSupabaseAdapter(db)
    e_adapter = EvaluatorSupabaseAdapter(db)

    # Participant sees only own team bundle (no evaluations/scores leaked)
    bundle = p_adapter.get_owned_team_bundle(PART_1, "team-1", owned_team_ids={"team-1"})
    assert bundle["team"]["memberCount"] == 2
    assert bundle["project"]["projectTitle"] == "Smart Triage"
    assert "evaluation" not in bundle
    assert "scores" not in bundle

    with pytest.raises(HTTPException) as p_forbid:
        p_adapter.get_owned_team_bundle(PART_2, "team-1", owned_team_ids={"team-2"})
    assert p_forbid.value.status_code == 403

    # Team capacity guard blocks when count >= 2
    with pytest.raises(HTTPException) as full_exc:
        p_adapter.assert_team_has_capacity("team-1")
    assert full_exc.value.status_code == 409

    # Evaluator identity exposes confirmed L1/L2 & mapped LEVEL_1/LEVEL_2
    ident = e_adapter.build_evaluator_identity(EVAL_A)
    assert ident["evaluationLevels"] == ["L1", "L2"]
    assert ident["accessLevels"] == ["LEVEL_1", "LEVEL_2"]

    # Missing assignment sets fail closed with 503
    with pytest.raises(HTTPException) as unconf_exc:
        e_adapter.list_assigned_teams(EVAL_A, assigned_team_ids=None)
    assert unconf_exc.value.status_code == 503

    with pytest.raises(HTTPException) as unconf_proj:
        e_adapter.get_assigned_project(EVAL_A, "proj-1", assigned_project_ids=None)
    assert unconf_proj.value.status_code == 503

    # Explicit assignment scoping enforced
    assigned = e_adapter.list_assigned_teams(EVAL_A, assigned_team_ids={"team-1"})
    assert [t["teamId"] for t in assigned] == ["team-1"]
    assert e_adapter.get_assigned_project(EVAL_A, "proj-1", assigned_project_ids={"proj-1"})["id"] == "proj-1"

    with pytest.raises(HTTPException) as e_forbid:
        e_adapter.get_assigned_project(EVAL_B, "proj-1", assigned_project_ids={"proj-2"})
    assert e_forbid.value.status_code == 403

    # Evaluation write validation rejects legacy status (422) & locks finalized (409)
    with pytest.raises(HTTPException) as bad_status:
        e_adapter.validate_evaluation_write(
            EVAL_A,
            assigned_evaluator_user_id=EVAL_A["id"],
            current_evaluation_status="draft",
            target_status="correction_requested",
        )
    assert bad_status.value.status_code == 422

    with pytest.raises(HTTPException) as locked_exc:
        e_adapter.validate_evaluation_write(
            EVAL_A,
            assigned_evaluator_user_id=EVAL_A["id"],
            current_evaluation_status="finalized",
            target_status="draft",
        )
    assert locked_exc.value.status_code == 409


def test_admin_adapter_and_confirmed_only_routes() -> None:
    store = _sample_store()
    db = TeammateDatabase(_FakeDBClient(store))
    a_adapter = AdminSupabaseAdapter(db)

    # Admin correction decision state transitions
    approved = a_adapter.validate_correction_decision(
        ADMIN_USER,
        correction_status="pending",
        evaluation_status="finalized",
        decision="approved",
    )
    assert approved["nextCorrectionStatus"] == "approved"
    assert approved["nextEvaluationStatus"] == "draft"

    rejected = a_adapter.validate_correction_decision(
        ADMIN_USER,
        correction_status="pending",
        evaluation_status="finalized",
        decision="rejected",
    )
    assert rejected["nextCorrectionStatus"] == "rejected"
    assert rejected["nextEvaluationStatus"] == "finalized"

    with pytest.raises(HTTPException) as already_decided:
        a_adapter.validate_correction_decision(
            ADMIN_USER,
            correction_status="approved",
            evaluation_status="draft",
            decision="rejected",
        )
    assert already_decided.value.status_code == 409

    # HTTP route checks for /api/admin/supabase/teams and /api/admin/supabase/rankings
    token_map = {
        "admin-tok": ({"sub": ADMIN_USER["id"], "email": ADMIN_USER["email"]}, ADMIN_USER, ["admin"]),
        "eval-tok": ({"sub": EVAL_A["id"], "email": EVAL_A["email"]}, EVAL_A, ["evaluator"]),
        "part-tok": ({"sub": PART_1["id"], "email": PART_1["email"]}, PART_1, ["participant"]),
    }

    def _verify(token: str, settings=None, **kwargs):
        return token_map[token][0]

    def _profile(uid: str):
        for claims, user, roles in token_map.values():
            if claims["sub"] == uid:
                return {"id": uid, "full_name": user["full_name"], "account_status": "active"}, roles
        return None, []

    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url="https://avjezfukuimxmjibcwaw.supabase.co",
    )
    try:
        with (
            patch("app.core.supabase_auth.verify_supabase_access_token", side_effect=_verify),
            patch("app.core.supabase_auth._fetch_profile_and_roles", side_effect=_profile),
            patch("app.routers.admin.get_supabase_client", return_value=_FakeDBClient(store)),
        ):
            client = TestClient(app)
            assert client.get("/api/admin/supabase/teams").status_code == 401
            assert client.get("/api/admin/supabase/rankings").status_code == 401
            assert (
                client.get("/api/admin/supabase/teams", headers={"Authorization": "Bearer part-tok"}).status_code
                == 403
            )
            assert (
                client.get("/api/admin/supabase/rankings", headers={"Authorization": "Bearer eval-tok"}).status_code
                == 403
            )

            teams_resp = client.get(
                "/api/admin/supabase/teams",
                headers={"Authorization": "Bearer admin-tok"},
            )
            assert teams_resp.status_code == 200
            teams_body = teams_resp.json()
            assert teams_body["total"] == 2
            assert teams_body["teamsExceedingMaxSizeCount"] == 1
            assert teams_body["maxTeamSize"] == 2

            rank_resp = client.get(
                "/api/admin/supabase/rankings?hackathonId=hack-1",
                headers={"Authorization": "Bearer admin-tok"},
            )
            assert rank_resp.status_code == 200
            rank_body = rank_resp.json()
            assert rank_body["total"] == 1
            assert rank_body["items"][0]["teamName"] == "Alpha Duo"
            assert rank_body["items"][0]["evaluationStatus"] == "finalized"
            assert rank_body["evaluationLevels"] == ["L1", "L2"]
    finally:
        app.dependency_overrides.clear()


class _RecordingQuery:
    def __init__(self, client: "_RecordingDBClient", table: str) -> None:
        self._client = client
        self._table = table
        self._filters: list[tuple[str, object]] = []
        self._op = "select"
        self._payload = None
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None

    def select(self, columns: str = "*", **_kwargs):
        self._op = "select"
        self._client.select_calls.append((self._table, columns))
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        self._client.update_calls.append((self._table, dict(payload)))
        return self

    def delete(self):
        self._op = "delete"
        self._client.delete_calls.append(self._table)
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

    def _match(self, row: dict) -> bool:
        return all(str(row.get(c)) == str(v) for c, v in self._filters)

    def execute(self):
        rows = self._client.store.setdefault(self._table, [])
        if self._op == "select":
            matched = [dict(r) for r in rows if self._match(r)]
            if self._range is not None:
                s, e = self._range
                matched = matched[s : e + 1]
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in items:
                row = {"id": item.get("id") or f"new-{len(rows) + 1}", **item}
                rows.append(row)
                inserted.append(dict(row))
            return SimpleNamespace(data=inserted)
        if self._op == "update":
            updated = []
            for row in rows:
                if self._match(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated)
        if self._op == "delete":
            kept = [r for r in rows if not self._match(r)]
            deleted = [dict(r) for r in rows if self._match(r)]
            self._client.store[self._table] = kept
            return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


class _RecordingRpcCall:
    def __init__(self, client: "_RecordingDBClient", fn_name: str, params: dict) -> None:
        self._client = client
        self._fn_name = fn_name
        self._params = params

    def execute(self):
        self._client.rpc_calls.append((self._fn_name, dict(self._params)))
        if self._client.rpc_error is not None:
            raise self._client.rpc_error
        if self._client.rpc_handler is not None:
            self._client.rpc_handler(self._client.store, self._params)
        return SimpleNamespace(data=None)


class _RecordingDBClient:
    def __init__(
        self,
        store: dict[str, list[dict]],
        *,
        rpc_error: Exception | None = None,
        rpc_handler=None,
    ) -> None:
        self.store = store
        self.select_calls: list[tuple[str, str]] = []
        self.update_calls: list[tuple[str, dict]] = []
        self.delete_calls: list[str] = []
        self.rpc_calls: list[tuple[str, dict]] = []
        self.rpc_error = rpc_error
        self.rpc_handler = rpc_handler

    def table(self, name: str) -> _RecordingQuery:
        return _RecordingQuery(self, name)

    def rpc(self, fn_name: str, params: dict | None = None) -> _RecordingRpcCall:
        return _RecordingRpcCall(self, fn_name, params or {})


def _eval_store_fixture() -> dict[str, list[dict]]:
    criteria = [
        ("c-1", "Problem Relevance", 10, 1),
        ("c-2", "Agent Architecture and Design", 15, 2),
        ("c-3", "Tool Integration and Action", 15, 3),
        ("c-4", "Testing, Reliability and Responsible AI", 10, 4),
        ("c-5", "Innovation and Originality", 15, 5),
        ("c-6", "Reasoning and Decision-Making", 15, 6),
        ("c-7", "Working Prototype and Demo", 15, 7),
        ("c-8", "Presentation", 5, 8),
    ]
    return {
        "hackathons": [{"id": "hack-1", "hackathon_name": "SA-ZVERSE-AI", "max_team_size": 2}],
        "teams": [
            {"id": "team-1", "team_name": "Alpha Duo", "college_name": "A", "department": "CSE"},
            {"id": "team-2", "team_name": "Beta Duo", "college_name": "B", "department": "ECE"},
        ],
        "projects": [
            {"id": "proj-1", "team_id": "team-1", "hackathon_id": "hack-1", "project_title": "Alpha"},
            {"id": "proj-2", "team_id": "team-2", "hackathon_id": "hack-1", "project_title": "Beta"},
        ],
        "evaluator_assignments": [
            {"id": "assign-1", "evaluator_id": "ev-a", "project_id": "proj-1", "evaluation_level": "L1", "assignment_status": "completed"},
        ],
        "rubric_versions": [
            {"id": "rv-1", "version_number": 1, "rubric_name": "Rubric", "approval_status": "proposed"},
        ],
        "evaluation_criteria": [
            {"id": cid, "rubric_version_id": "rv-1", "criterion_name": name, "description": "", "max_marks": mx, "display_order": order}
            for cid, name, mx, order in criteria
        ],
        "evaluations": [
            {"id": "eval-1", "assignment_id": "assign-1", "rubric_version_id": "rv-1", "evaluation_status": "finalized", "total_score": 80.0},
        ],
        "evaluation_scores": [
            {"id": f"s-{cid}", "evaluation_id": "eval-1", "rubric_version_id": "rv-1", "criterion_id": cid, "max_marks": mx, "score": mx - 2 if cid != "c-8" else 4}
            for cid, _name, mx, _order in criteria
        ],
        "rankings": [],
        "ranking_audit_history": [],
    }


def _simulate_020_rpc(store: dict[str, list[dict]], params: dict, *, actor_id: str | None = ADMIN_USER["id"]) -> None:
    """Faithful in-memory simulation of migration 020's atomic PL/pgSQL RPC."""
    target_hackathon_id = str(params.get("target_hackathon_id") or "")
    if not actor_id:
        raise RuntimeError("Only admins can generate rankings.")
    if not any(str(h.get("id")) == target_hackathon_id for h in store.get("hackathons", [])):
        raise RuntimeError("Hackathon not found.")

    rankings = store.setdefault("rankings", [])
    existing_for_hack = [r for r in rankings if str(r.get("hackathon_id")) == target_hackathon_id]
    if any(bool(r.get("submitted_to_admin")) for r in existing_for_hack):
        raise RuntimeError(
            f"Cannot regenerate rankings for hackathon {target_hackathon_id}: rankings have already been submitted to Admin."
        )

    projects = [p for p in store.get("projects", []) if str(p.get("hackathon_id")) == target_hackathon_id]
    criteria = {str(c["id"]): c for c in store.get("evaluation_criteria", [])}
    scored: list[dict] = []
    for p in projects:
        pid = str(p["id"])
        l1_ids = {
            str(a["id"])
            for a in store.get("evaluator_assignments", [])
            if str(a.get("project_id")) == pid and str(a.get("evaluation_level")) == "L1"
        }
        evs = [
            e for e in store.get("evaluations", [])
            if str(e.get("assignment_id")) in l1_ids and str(e.get("evaluation_status")) == "finalized"
        ]
        if len(evs) > 1:
            raise RuntimeError(
                f"Cannot regenerate rankings for hackathon {target_hackathon_id}: one or more projects have multiple finalized L1 evaluations."
            )
        if not evs:
            continue
        ev = evs[0]
        scores = [s for s in store.get("evaluation_scores", []) if str(s.get("evaluation_id")) == str(ev["id"])]
        if not scores:
            continue
        total = round(sum(float(s["score"]) for s in scores), 2)
        s15 = round(sum(float(s["score"]) for s in scores if int(s["max_marks"]) == 15), 2)
        s10 = round(sum(float(s["score"]) for s in scores if int(s["max_marks"]) == 10), 2)
        pres = round(sum(
            float(s["score"]) for s in scores
            if str(criteria.get(str(s["criterion_id"]), {}).get("criterion_name") or "") == "Presentation"
        ), 2)
        scored.append({
            "hackathon_id": target_hackathon_id,
            "project_id": pid,
            "evaluation_id": str(ev["id"]),
            "total_score": total,
            "score_15_marks": s15,
            "score_10_marks": s10,
            "presentation_score": pres,
        })

    scored_pids = {r["project_id"] for r in scored}
    if any(
        (r.get("final_rank") is not None or r.get("manual_adjustment_reason") is not None)
        and str(r["project_id"]) not in scored_pids
        for r in existing_for_hack
    ):
        raise RuntimeError(
            f"Cannot regenerate rankings for hackathon {target_hackathon_id}: a manually adjusted ranking row no longer has a finalized L1 evaluation."
        )

    store["rankings"] = [
        r for r in rankings
        if not (
            str(r.get("hackathon_id")) == target_hackathon_id
            and str(r["project_id"]) not in scored_pids
            and r.get("final_rank") is None
            and r.get("manual_adjustment_reason") is None
            and not bool(r.get("submitted_to_admin"))
        )
    ]

    scored.sort(key=lambda r: (-r["total_score"], -r["score_15_marks"], -r["score_10_marks"], -r["presentation_score"]))
    prev_key = None
    rank_pos = 0
    for idx, row in enumerate(scored, start=1):
        key = (row["total_score"], row["score_15_marks"], row["score_10_marks"], row["presentation_score"])
        if key != prev_key:
            rank_pos = idx
            prev_key = key
        row["rank_position"] = rank_pos

    existing_by_pid = {
        str(r["project_id"]): r
        for r in store["rankings"]
        if str(r.get("hackathon_id")) == target_hackathon_id
    }
    audits = store.setdefault("ranking_audit_history", [])
    for row in scored:
        pid = row["project_id"]
        prev = existing_by_pid.get(pid)
        if prev:
            changed = (
                prev.get("rank_position") != row["rank_position"]
                or round(float(prev.get("total_score") or 0), 2) != row["total_score"]
                or round(float(prev.get("score_15_marks") or 0), 2) != row["score_15_marks"]
                or round(float(prev.get("score_10_marks") or 0), 2) != row["score_10_marks"]
                or round(float(prev.get("presentation_score") or 0), 2) != row["presentation_score"]
                or str(prev.get("evaluation_id") or "") != row["evaluation_id"]
            )
            prev_rank = prev.get("rank_position")
            prev.update({
                "evaluation_id": row["evaluation_id"],
                "rank_position": row["rank_position"],
                "total_score": row["total_score"],
                "score_15_marks": row["score_15_marks"],
                "score_10_marks": row["score_10_marks"],
                "presentation_score": row["presentation_score"],
            })
            if changed:
                audits.append({
                    "id": f"aud-{len(audits) + 1}",
                    "ranking_id": prev["id"],
                    "project_id": pid,
                    "action": "generated",
                    "actor_id": actor_id,
                    "previous_rank": prev_rank,
                    "new_rank": row["rank_position"],
                })
        else:
            new_row = {"id": f"rank-{len(store['rankings']) + 1}", "submitted_to_admin": False, **row}
            store["rankings"].append(new_row)
            audits.append({
                "id": f"aud-{len(audits) + 1}",
                "ranking_id": new_row["id"],
                "project_id": pid,
                "action": "generated",
                "actor_id": actor_id,
                "previous_rank": None,
                "new_rank": row["rank_position"],
            })


def test_generate_l1_rankings_blocks_submitted_to_admin_fail_fast() -> None:
    store = {
        "hackathons": [{"id": "hack-1", "hackathon_name": "SA-ZVERSE-AI", "max_team_size": 2}],
        "projects": [{"id": "proj-1", "team_id": "team-1", "hackathon_id": "hack-1"}],
        "rankings": [
            {
                "id": "rank-1",
                "hackathon_id": "hack-1",
                "project_id": "proj-1",
                "evaluation_id": "eval-1",
                "rank_position": 1,
                "final_rank": None,
                "manual_adjustment_reason": None,
                "submitted_to_admin": True,
                "submission_note": "Submitted snapshot",
                "total_score": 91.5,
                "score_15_marks": 68,
                "score_10_marks": 19,
                "presentation_score": 4.5,
            }
        ],
    }
    service_client = _RecordingDBClient(store)
    rpc_client = _RecordingDBClient(store, rpc_handler=_simulate_020_rpc)
    db = TeammateDatabase(service_client)
    adapter = AdminSupabaseAdapter(db)

    with pytest.raises(HTTPException) as exc:
        adapter.generate_l1_rankings(ADMIN_USER, "hack-1", rpc_client=rpc_client)

    assert exc.value.status_code == 409
    assert "submitted to Admin" in str(exc.value.detail)
    assert rpc_client.rpc_calls == [("generate_l1_rankings", {"target_hackathon_id": "hack-1"})]
    assert service_client.update_calls == []
    assert service_client.delete_calls == []


@pytest.mark.parametrize(
    "manual_fields",
    [
        {"final_rank": 1, "manual_adjustment_reason": None, "submitted_to_admin": False},
        {"final_rank": None, "manual_adjustment_reason": "Tie-break panel decision", "submitted_to_admin": False},
        {"final_rank": None, "manual_adjustment_reason": "", "submitted_to_admin": False},
    ],
)
def test_generate_l1_rankings_blocks_stale_manual_adjustment_with_409(
    manual_fields: dict[str, object],
) -> None:
    store = _eval_store_fixture()
    store["rankings"] = [
        {
            "id": "rank-stale-manual",
            "hackathon_id": "hack-1",
            "project_id": "proj-2",
            "evaluation_id": "eval-old-2",
            "rank_position": 2,
            "total_score": 70.0,
            "score_15_marks": 50.0,
            "score_10_marks": 16.0,
            "presentation_score": 4.0,
            **manual_fields,
        }
    ]
    service_client = _RecordingDBClient(store)
    rpc_client = _RecordingDBClient(store, rpc_handler=_simulate_020_rpc)
    adapter = AdminSupabaseAdapter(TeammateDatabase(service_client))

    with pytest.raises(HTTPException) as exc:
        adapter.generate_l1_rankings(ADMIN_USER, "hack-1", rpc_client=rpc_client)

    assert exc.value.status_code == 409
    assert "manually adjusted ranking row" in str(exc.value.detail)
    assert rpc_client.rpc_calls == [("generate_l1_rankings", {"target_hackathon_id": "hack-1"})]
    assert service_client.update_calls == []
    assert service_client.delete_calls == []


def test_generate_l1_rankings_preserves_manual_fields_deletes_only_unprotected_stale_and_logs_tie_break_audit() -> None:
    store = _eval_store_fixture()
    store["rankings"] = [
        {
            "id": "rank-keep-id",
            "hackathon_id": "hack-1",
            "project_id": "proj-1",
            "evaluation_id": "eval-1",
            "rank_position": 1,
            "final_rank": 2,
            "manual_adjustment_reason": "Committee tie-break",
            "submitted_to_admin": False,
            "submission_note": "Keep this note",
            "total_score": 85.0,
            "score_15_marks": 64.0,
            "score_10_marks": 17.0,
            "presentation_score": 4.0,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "id": "rank-stale-unprotected",
            "hackathon_id": "hack-1",
            "project_id": "proj-2",
            "evaluation_id": "eval-stale",
            "rank_position": 2,
            "final_rank": None,
            "manual_adjustment_reason": None,
            "submitted_to_admin": False,
            "submission_note": None,
            "total_score": 70.0,
            "score_15_marks": 50.0,
            "score_10_marks": 16.0,
            "presentation_score": 4.0,
        },
    ]
    service_client = _RecordingDBClient(store)
    rpc_client = _RecordingDBClient(store, rpc_handler=_simulate_020_rpc)
    adapter = AdminSupabaseAdapter(TeammateDatabase(service_client))

    result = adapter.generate_l1_rankings(ADMIN_USER, "hack-1", rpc_client=rpc_client)

    assert rpc_client.rpc_calls == [("generate_l1_rankings", {"target_hackathon_id": "hack-1"})]
    assert result["generatedCount"] == 1
    assert len(store["rankings"]) == 1
    kept = store["rankings"][0]
    assert kept["id"] == "rank-keep-id"
    assert kept["final_rank"] == 2
    assert kept["manual_adjustment_reason"] == "Committee tie-break"
    assert kept["submitted_to_admin"] is False
    assert kept["submission_note"] == "Keep this note"
    assert kept["score_15_marks"] == 65.0
    assert kept["score_10_marks"] == 16.0

    assert len(store["ranking_audit_history"]) == 1
    audit = store["ranking_audit_history"][0]
    assert audit["ranking_id"] == "rank-keep-id"
    assert audit["action"] == "generated"
    assert audit["actor_id"] == ADMIN_USER["id"]
    assert audit["previous_rank"] == 1
    assert audit["new_rank"] == 1

    # No-op repeat creates 0 duplicate audit entries
    adapter.generate_l1_rankings(ADMIN_USER, "hack-1", rpc_client=rpc_client)
    assert len(store["ranking_audit_history"]) == 1


def test_generate_l1_rankings_rejects_duplicate_finalized_l1_evaluations() -> None:
    store = _eval_store_fixture()
    store["evaluator_assignments"].append(
        {"id": "assign-1b", "evaluator_id": "ev-b", "project_id": "proj-1", "evaluation_level": "L1", "assignment_status": "completed"}
    )
    store["evaluations"].append(
        {"id": "eval-1b", "assignment_id": "assign-1b", "rubric_version_id": "rv-1", "evaluation_status": "finalized", "total_score": 82.0}
    )
    store["evaluation_scores"].append(
        {"id": "s-dup", "evaluation_id": "eval-1b", "rubric_version_id": "rv-1", "criterion_id": "c-1", "max_marks": 10, "score": 8}
    )
    service_client = _RecordingDBClient(store)
    rpc_client = _RecordingDBClient(store, rpc_handler=_simulate_020_rpc)
    adapter = AdminSupabaseAdapter(TeammateDatabase(service_client))

    with pytest.raises(HTTPException) as exc:
        adapter.generate_l1_rankings(ADMIN_USER, "hack-1", rpc_client=rpc_client)

    assert exc.value.status_code == 409
    assert "multiple finalized L1 evaluations" in str(exc.value.detail)


def test_generate_l1_rankings_rpc_auth_and_error_mapping() -> None:
    from app.services.supabase_client import get_user_scoped_supabase_client

    store = _eval_store_fixture()
    service_client = _RecordingDBClient(store)
    adapter = AdminSupabaseAdapter(TeammateDatabase(service_client))

    # Non-admin user rejected
    with pytest.raises(HTTPException) as non_admin:
        adapter.generate_l1_rankings(EVAL_A, "hack-1", rpc_client=_RecordingDBClient(store))
    assert non_admin.value.status_code == 403

    # Missing rpc_client fails closed (503)
    with pytest.raises(HTTPException) as no_rpc:
        adapter.generate_l1_rankings(ADMIN_USER, "hack-1", rpc_client=None)
    assert no_rpc.value.status_code == 503

    # DB RPC error mappings: 403, 404, 500
    with pytest.raises(HTTPException) as rpc_403:
        adapter.generate_l1_rankings(
            ADMIN_USER,
            "hack-1",
            rpc_client=_RecordingDBClient(store, rpc_error=RuntimeError("Only admins can generate rankings.")),
        )
    assert rpc_403.value.status_code == 403

    with pytest.raises(HTTPException) as rpc_404:
        adapter.generate_l1_rankings(
            ADMIN_USER,
            "missing",
            rpc_client=_RecordingDBClient(store, rpc_error=RuntimeError("Hackathon not found.")),
        )
    assert rpc_404.value.status_code == 404

    with pytest.raises(HTTPException) as rpc_500:
        adapter.generate_l1_rankings(
            ADMIN_USER,
            "hack-1",
            rpc_client=_RecordingDBClient(store, rpc_error=RuntimeError("internal secret detail")),
        )
    assert rpc_500.value.status_code == 500
    assert "secret" not in str(rpc_500.value.detail)

    # User-scoped client helper rejects empty token (401) and missing publishable key (503)
    with pytest.raises(HTTPException) as empty_tok:
        get_user_scoped_supabase_client("")
    assert empty_tok.value.status_code == 401

    with patch(
        "app.services.supabase_client.get_settings",
        return_value=Settings(
            environment="development",
            jwt_secret_key="",
            supabase_url="https://avjezfukuimxmjibcwaw.supabase.co",
            supabase_service_role_key="sb_secret_not_used",
            supabase_publishable_key="",
        ),
    ):
        with pytest.raises(HTTPException) as missing_pub:
            get_user_scoped_supabase_client("admin-jwt")
        assert missing_pub.value.status_code == 503


def test_rankings_repository_defense_in_depth_guards() -> None:
    store = {
        "rankings": [
            {
                "id": "rank-prot",
                "hackathon_id": "hack-1",
                "project_id": "proj-1",
                "evaluation_id": "eval-1",
                "rank_position": 1,
                "final_rank": 2,
                "manual_adjustment_reason": "Override",
                "submitted_to_admin": False,
                "submission_note": None,
                "total_score": 90.0,
                "score_15_marks": 66,
                "score_10_marks": 19,
                "presentation_score": 5.0,
            }
        ]
    }
    db = TeammateDatabase(_RecordingDBClient(store))

    with pytest.raises(ValueError):
        db.rankings.update_computed_fields("rank-prot", {"final_rank": 1})
    with pytest.raises(ValueError):
        db.rankings.update_computed_fields("rank-prot", {"submitted_to_admin": True})
    with pytest.raises(ValueError):
        db.rankings.delete_unprotected_by_id("rank-prot")
    with pytest.raises(ValueError):
        db.rankings.replace_for_hackathon("hack-1", [])


def test_generate_l1_rankings_http_route_returns_409_for_submitted_rankings() -> None:
    store = {
        "hackathons": [{"id": "hack-1", "hackathon_name": "SA-ZVERSE-AI", "max_team_size": 2}],
        "rankings": [
            {
                "id": "rank-1",
                "hackathon_id": "hack-1",
                "project_id": "proj-1",
                "evaluation_id": "eval-1",
                "rank_position": 1,
                "final_rank": 2,
                "manual_adjustment_reason": "Manual review",
                "submitted_to_admin": True,
                "total_score": 90.0,
                "score_15_marks": 66,
                "score_10_marks": 19,
                "presentation_score": 5.0,
            }
        ],
    }
    rec_client = _RecordingDBClient(store)
    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url="https://avjezfukuimxmjibcwaw.supabase.co",
    )
    try:
        with (
            patch(
                "app.core.supabase_auth.verify_supabase_access_token",
                return_value={"sub": ADMIN_USER["id"], "email": ADMIN_USER["email"]},
            ),
            patch(
                "app.core.supabase_auth._fetch_profile_and_roles",
                return_value=(
                    {"id": ADMIN_USER["id"], "full_name": "Admin One", "account_status": "active"},
                    ["admin"],
                ),
            ),
            patch("app.routers.admin.get_supabase_client", return_value=rec_client),
            patch(
                "app.routers.admin.get_user_scoped_supabase_client",
                side_effect=lambda _tok: _RecordingDBClient(store, rpc_handler=_simulate_020_rpc),
            ),
        ):
            http_client = TestClient(app)
            # Unauthenticated -> 401; non-admin -> 403; submitted_to_admin -> 409
            assert http_client.post("/api/admin/supabase/rankings/generate?hackathonId=hack-1").status_code == 401
            resp = http_client.post(
                "/api/admin/supabase/rankings/generate?hackathonId=hack-1",
                headers={"Authorization": "Bearer admin-tok"},
            )
            assert resp.status_code == 409
            assert rec_client.delete_calls == []
    finally:
        app.dependency_overrides.clear()


def test_migration_019_repository_enum_validation() -> None:
    store = {"project_submissions": [], "ranking_audit_history": [], "domains": []}
    db = TeammateDatabase(_FakeDBClient(store))

    created_domain = db.domains.create({"name": "Healthcare & Life Sciences", "is_active": True})
    assert created_domain["name"] == "Healthcare & Life Sciences"

    created_sub = db.project_submissions.create(
        {
            "project_id": "proj-1",
            "video_url": "https://drive.google.com/file/d/abc/view",
            "copy_status": "submitted",
            "submission_status": "draft",
        }
    )
    assert created_sub["copy_status"] == "submitted"
    with pytest.raises(ValueError):
        db.project_submissions.create({"project_id": "proj-1", "copy_status": "invalid_status"})

    created_audit = db.ranking_audit_history.create(
        {
            "ranking_id": "rank-1",
            "project_id": "proj-1",
            "action": "manual_adjustment",
            "previous_rank": 2,
            "new_rank": 1,
            "reason": "Committee tie-break",
        }
    )
    assert created_audit["action"] == "manual_adjustment"
    with pytest.raises(ValueError):
        db.ranking_audit_history.create(
            {"project_id": "proj-1", "action": "deleted_silently"}
        )
