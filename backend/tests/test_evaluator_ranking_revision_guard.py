"""Offline regression tests for the Migration 027 backend guard in
EvaluatorSupabaseAdapter.generate_l1_rankings.

Covers:
1. Submitted (unpublished) rankings WITH a newly finalized L1 project -> allowed (RPC invoked).
2. Submitted (unpublished) rankings WITHOUT a newly finalized L1 project -> 409 (RPC not invoked).
3. Already published rankings (even with a newly finalized L1 project) -> 409 (RPC not invoked).
4. Unauthorized evaluator (no assignment in target hackathon) -> 403 (RPC not invoked).
5. L2-only evaluator (assigned only evaluation_level='L2') -> 403 (RPC not invoked).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app.services.teammate_adapters import EvaluatorSupabaseAdapter
from app.repositories.teammate_schema import TeammateDatabase

HACK_ID = "11111111-1111-1111-1111-111111111111"
OTHER_HACK_ID = "22222222-2222-2222-2222-222222222222"

EVAL_L1_PROFILE = "aaaa1111-1111-1111-1111-111111111111"
EVAL_L1_ID = "eeee1111-1111-1111-1111-111111111111"

EVAL_L2_PROFILE = "aaaa2222-2222-2222-2222-222222222222"
EVAL_L2_ID = "eeee2222-2222-2222-2222-222222222222"

EVAL_OTHER_PROFILE = "aaaa3333-3333-3333-3333-333333333333"
EVAL_OTHER_ID = "eeee3333-3333-3333-3333-333333333333"

TEAM_1 = "t1111111-1111-1111-1111-111111111111"
TEAM_2 = "t2222222-2222-2222-2222-222222222222"
PROJ_1 = "p1111111-1111-1111-1111-111111111111"
PROJ_2 = "p2222222-2222-2222-2222-222222222222"
ASSIGN_L1_P1 = "a1111111-1111-1111-1111-111111111111"
ASSIGN_L1_P2 = "a2222222-2222-2222-2222-222222222222"
ASSIGN_L2_P1 = "a3333333-3333-3333-3333-333333333333"
EVAL_REC_P1 = "ev111111-1111-1111-1111-111111111111"
EVAL_REC_P2 = "ev222222-2222-2222-2222-222222222222"
DOM_ID = "d1111111-1111-1111-1111-111111111111"


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict[str, Any]]], table: str) -> None:
        self._store = store
        self._table = table
        self._filters: list[tuple[str, str, Any]] = []
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None

    def select(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
        return self

    def eq(self, col: str, val: Any) -> "_FakeQuery":
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list[Any]) -> "_FakeQuery":
        self._filters.append(("in", col, list(vals)))
        return self

    def order(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
        return self

    def limit(self, n: int) -> "_FakeQuery":
        self._limit = n
        return self

    def range(self, start: int, end: int) -> "_FakeQuery":
        self._range = (start, end)
        return self

    def execute(self) -> SimpleNamespace:
        rows = [dict(r) for r in self._store.get(self._table, [])]
        for op, col, val in self._filters:
            if op == "eq":
                rows = [r for r in rows if str(r.get(col)) == str(val)]
            elif op == "in":
                allowed = {str(v) for v in val}
                rows = [r for r in rows if str(r.get(col)) in allowed]
        if self._range is not None:
            start, end = self._range
            rows = rows[start : end + 1]
        elif self._limit is not None:
            rows = rows[: self._limit]
        return SimpleNamespace(data=rows)


class _FakeSupabase:
    def __init__(self, store: dict[str, list[dict[str, Any]]]) -> None:
        self.store = store

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.store, name)


class _FakeRpcClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def rpc(self, fn_name: str, params: dict[str, Any]) -> Any:
        self.calls.append((fn_name, params))

        class _Runner:
            def execute(self) -> SimpleNamespace:
                return SimpleNamespace(data=None)

        return _Runner()


def _base_store(
    *,
    include_second_ranked: bool,
    submitted_to_admin: bool,
    admin_review_status: str = "pending",
    extra_assignments: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    assignments = [
        {
            "id": ASSIGN_L1_P1,
            "evaluator_id": EVAL_L1_ID,
            "project_id": PROJ_1,
            "evaluation_level": "L1",
        },
        {
            "id": ASSIGN_L1_P2,
            "evaluator_id": EVAL_L1_ID,
            "project_id": PROJ_2,
            "evaluation_level": "L1",
        },
    ]
    if extra_assignments:
        assignments.extend(extra_assignments)

    rankings = [
        {
            "id": "r1111111-1111-1111-1111-111111111111",
            "hackathon_id": HACK_ID,
            "project_id": PROJ_1,
            "evaluation_id": EVAL_REC_P1,
            "rank_position": 1,
            "total_score": 54.0,
            "score_15_marks": 10.0,
            "score_10_marks": 9.0,
            "presentation_score": 8.0,
            "submitted_to_admin": submitted_to_admin,
            "admin_review_status": admin_review_status,
        }
    ]
    if include_second_ranked:
        rankings.append(
            {
                "id": "r2222222-2222-2222-2222-222222222222",
                "hackathon_id": HACK_ID,
                "project_id": PROJ_2,
                "evaluation_id": EVAL_REC_P2,
                "rank_position": 2,
                "total_score": 54.0,
                "score_15_marks": 8.0,
                "score_10_marks": 5.0,
                "presentation_score": 7.0,
                "submitted_to_admin": submitted_to_admin,
                "admin_review_status": admin_review_status,
            }
        )

    return {
        "hackathons": [
            {"id": HACK_ID, "hackathon_name": "SA-ZVERSE-AI", "status": "registration_open"},
            {"id": OTHER_HACK_ID, "hackathon_name": "Other Event", "status": "closed"},
        ],
        "domains": [{"id": DOM_ID, "name": "Healthcare & Life Sciences", "is_active": True}],
        "profiles": [
            {"id": EVAL_L1_PROFILE, "full_name": "Eval L1", "email": "l1@sazverse.dev", "role": "evaluator"},
            {"id": EVAL_L2_PROFILE, "full_name": "Eval L2", "email": "l2@sazverse.dev", "role": "evaluator"},
            {"id": EVAL_OTHER_PROFILE, "full_name": "Eval Other", "email": "other@sazverse.dev", "role": "evaluator"},
        ],
        "evaluators": [
            {"id": EVAL_L1_ID, "profile_id": EVAL_L1_PROFILE, "designation": "Lead Evaluator"},
            {"id": EVAL_L2_ID, "profile_id": EVAL_L2_PROFILE, "designation": "L2 Evaluator"},
            {"id": EVAL_OTHER_ID, "profile_id": EVAL_OTHER_PROFILE, "designation": "Unassigned"},
        ],
        "teams": [
            {"id": TEAM_1, "hackathon_id": HACK_ID, "team_name": "TEST_DRIVE_COPY_SOLO"},
            {"id": TEAM_2, "hackathon_id": HACK_ID, "team_name": "Testing"},
        ],
        "projects": [
            {"id": PROJ_1, "hackathon_id": HACK_ID, "team_id": TEAM_1, "project_title": "Project One", "domain_id": DOM_ID},
            {"id": PROJ_2, "hackathon_id": HACK_ID, "team_id": TEAM_2, "project_title": "Project Two", "domain_id": DOM_ID},
        ],
        "project_submissions": [
            {"project_id": PROJ_1, "submission_status": "submitted", "submitted_at": "2026-12-20T10:00:00Z"},
            {"project_id": PROJ_2, "submission_status": "submitted", "submitted_at": "2026-12-20T11:00:00Z"},
        ],
        "evaluator_assignments": assignments,
        "evaluations": [
            {"id": EVAL_REC_P1, "assignment_id": ASSIGN_L1_P1, "evaluation_status": "finalized", "total_score": 54.0},
            {"id": EVAL_REC_P2, "assignment_id": ASSIGN_L1_P2, "evaluation_status": "finalized", "total_score": 54.0},
        ],
        "evaluation_correction_requests": [],
        "evaluation_scores": [],
        "evaluation_criteria": [],
        "rankings": rankings,
        "ranking_audit_history": [],
    }


def _eval_user(profile_id: str, email: str) -> dict[str, Any]:
    return {"id": profile_id, "email": email, "role": "evaluator", "full_name": "Evaluator"}


def test_submitted_rankings_with_newly_finalized_team_allows_regeneration() -> None:
    store = _base_store(
        include_second_ranked=False,
        submitted_to_admin=True,
        admin_review_status="pending",
    )
    adapter = EvaluatorSupabaseAdapter(TeammateDatabase(_FakeSupabase(store)))
    rpc = _FakeRpcClient()

    result = adapter.generate_l1_rankings(
        _eval_user(EVAL_L1_PROFILE, "l1@sazverse.dev"),
        hackathon_id=HACK_ID,
        rpc_client=rpc,
    )

    assert rpc.calls == [("generate_l1_rankings", {"target_hackathon_id": HACK_ID})]
    assert result["stage"]["level2Unlocked"] is True


def test_submitted_rankings_without_newly_finalized_team_returns_409() -> None:
    store = _base_store(
        include_second_ranked=True,
        submitted_to_admin=True,
        admin_review_status="pending",
    )
    adapter = EvaluatorSupabaseAdapter(TeammateDatabase(_FakeSupabase(store)))
    rpc = _FakeRpcClient()

    with pytest.raises(HTTPException) as exc_info:
        adapter.generate_l1_rankings(
            _eval_user(EVAL_L1_PROFILE, "l1@sazverse.dev"),
            hackathon_id=HACK_ID,
            rpc_client=rpc,
        )

    assert exc_info.value.status_code == 409
    assert "no newly finalized l1 projects" in str(exc_info.value.detail).lower()
    assert rpc.calls == []


def test_published_rankings_remain_immutable_even_with_newly_finalized_team() -> None:
    store = _base_store(
        include_second_ranked=False,
        submitted_to_admin=True,
        admin_review_status="published",
    )
    adapter = EvaluatorSupabaseAdapter(TeammateDatabase(_FakeSupabase(store)))
    rpc = _FakeRpcClient()

    with pytest.raises(HTTPException) as exc_info:
        adapter.generate_l1_rankings(
            _eval_user(EVAL_L1_PROFILE, "l1@sazverse.dev"),
            hackathon_id=HACK_ID,
            rpc_client=rpc,
        )

    assert exc_info.value.status_code == 409
    assert "published" in str(exc_info.value.detail).lower()
    assert rpc.calls == []


def test_unauthorized_evaluator_blocked_with_403() -> None:
    store = _base_store(
        include_second_ranked=False,
        submitted_to_admin=True,
        admin_review_status="pending",
    )
    adapter = EvaluatorSupabaseAdapter(TeammateDatabase(_FakeSupabase(store)))
    rpc = _FakeRpcClient()

    with pytest.raises(HTTPException) as exc_info:
        adapter.generate_l1_rankings(
            _eval_user(EVAL_OTHER_PROFILE, "other@sazverse.dev"),
            hackathon_id=HACK_ID,
            rpc_client=rpc,
        )

    assert exc_info.value.status_code == 403
    assert rpc.calls == []


def test_l2_only_evaluator_blocked_with_403() -> None:
    store = _base_store(
        include_second_ranked=False,
        submitted_to_admin=True,
        admin_review_status="pending",
        extra_assignments=[
            {
                "id": ASSIGN_L2_P1,
                "evaluator_id": EVAL_L2_ID,
                "project_id": PROJ_1,
                "evaluation_level": "L2",
            }
        ],
    )
    adapter = EvaluatorSupabaseAdapter(TeammateDatabase(_FakeSupabase(store)))
    rpc = _FakeRpcClient()

    with pytest.raises(HTTPException) as exc_info:
        adapter.generate_l1_rankings(
            _eval_user(EVAL_L2_PROFILE, "l2@sazverse.dev"),
            hackathon_id=HACK_ID,
            rpc_client=rpc,
        )

    assert exc_info.value.status_code == 403
    assert "level 1" in str(exc_info.value.detail).lower()
    assert rpc.calls == []
