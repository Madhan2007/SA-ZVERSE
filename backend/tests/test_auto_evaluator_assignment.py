"""
Focused offline tests for automatic default evaluator assignment during
participant registration (`ParticipantSupabaseAdapter.ensure_default_evaluator_assignments`).

Zero live Supabase writes, zero live Google Drive calls.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.services.teammate_adapters import (
    EvaluatorSupabaseAdapter,
    ParticipantSupabaseAdapter,
)

LEAD_EVAL_ID = "eval-lead-001"
LEAD_PROFILE_ID = "profile-lead-001"
OTHER_EVAL_ID = "eval-other-002"
OTHER_PROFILE_ID = "profile-other-002"
PROJ_ID = "proj-auto-001"
TEAM_ID = "team-auto-001"


class _FakeAssignmentsRepo:
    def __init__(self, initial: list[dict] | None = None) -> None:
        self.rows: list[dict] = list(initial or [])
        self._counter = 0

    def list_for_project(self, project_id: str) -> list[dict]:
        return [r for r in self.rows if r["project_id"] == project_id]

    def list_for_evaluator(self, evaluator_id: str) -> list[dict]:
        return [r for r in self.rows if r["evaluator_id"] == evaluator_id]

    def list_all(self, *, page_size: int = 500) -> list[dict]:
        return list(self.rows)

    def create(self, payload: dict) -> dict:
        self._counter += 1
        row = {"id": f"assign-{self._counter}", **payload}
        self.rows.append(row)
        return row


def _make_adapter(evaluators: list[dict], initial_assignments: list[dict] | None = None):
    assignments_repo = _FakeAssignmentsRepo(initial_assignments)
    db = SimpleNamespace(
        evaluators=SimpleNamespace(list_all=lambda **_kw: list(evaluators)),
        evaluator_assignments=assignments_repo,
        client=MagicMock(),
    )
    return ParticipantSupabaseAdapter(db), assignments_repo, db


def test_auto_assigns_l1_and_l2_to_single_active_evaluator():
    adapter, repo, _ = _make_adapter(
        [{"id": LEAD_EVAL_ID, "profile_id": LEAD_PROFILE_ID, "designation": "Lead Evaluator (L1 & L2)"}]
    )

    created = adapter.ensure_default_evaluator_assignments(PROJ_ID)

    assert len(created) == 2
    assert len(repo.rows) == 2
    assert {(r["evaluator_id"], r["project_id"], r["evaluation_level"], r["assignment_status"]) for r in repo.rows} == {
        (LEAD_EVAL_ID, PROJ_ID, "L1", "assigned"),
        (LEAD_EVAL_ID, PROJ_ID, "L2", "assigned"),
    }


def test_idempotent_no_duplicate_assignments_and_preserves_completed():
    existing = [
        {
            "id": "existing-l1",
            "evaluator_id": LEAD_EVAL_ID,
            "project_id": PROJ_ID,
            "evaluation_level": "L1",
            "assignment_status": "completed",
        }
    ]
    adapter, repo, _ = _make_adapter(
        [{"id": LEAD_EVAL_ID, "profile_id": LEAD_PROFILE_ID, "designation": "Lead Evaluator"}],
        initial_assignments=existing,
    )

    created = adapter.ensure_default_evaluator_assignments(PROJ_ID)
    assert len(created) == 1  # Only L2 created
    assert len(repo.rows) == 2
    l1_row = next(r for r in repo.rows if r["evaluation_level"] == "L1")
    assert l1_row["id"] == "existing-l1"
    assert l1_row["assignment_status"] == "completed"

    # Second call creates nothing
    created_again = adapter.ensure_default_evaluator_assignments(PROJ_ID)
    assert created_again == []
    assert len(repo.rows) == 2


def test_selects_unique_lead_evaluator_when_multiple_exist():
    adapter, repo, _ = _make_adapter(
        [
            {"id": LEAD_EVAL_ID, "profile_id": LEAD_PROFILE_ID, "designation": "Lead Evaluator (L1 & L2)"},
            {"id": OTHER_EVAL_ID, "profile_id": OTHER_PROFILE_ID, "designation": "Guest Reviewer"},
        ]
    )

    adapter.ensure_default_evaluator_assignments(PROJ_ID)

    assert len(repo.rows) == 2
    assert all(r["evaluator_id"] == LEAD_EVAL_ID for r in repo.rows)


def test_missing_or_ambiguous_evaluator_fails_loudly():
    no_eval_adapter, _, _ = _make_adapter([])
    with pytest.raises(HTTPException) as exc1:
        no_eval_adapter.ensure_default_evaluator_assignments(PROJ_ID)
    assert exc1.value.status_code == 500

    ambiguous_adapter, _, _ = _make_adapter(
        [
            {"id": LEAD_EVAL_ID, "profile_id": LEAD_PROFILE_ID, "designation": "Reviewer"},
            {"id": OTHER_EVAL_ID, "profile_id": OTHER_PROFILE_ID, "designation": "Reviewer"},
        ]
    )
    with pytest.raises(HTTPException) as exc2:
        ambiguous_adapter.ensure_default_evaluator_assignments(PROJ_ID)
    assert exc2.value.status_code == 500


def test_rollback_deletes_assignments_before_project():
    adapter, _, db = _make_adapter([])
    delete_order: list[tuple[str, str, str]] = []

    def _table(name: str):
        tbl = MagicMock()
        def _delete():
            d = MagicMock()
            def _eq(col: str, val: str):
                e = MagicMock()
                e.execute.side_effect = lambda: delete_order.append((name, col, val))
                return e
            d.eq.side_effect = _eq
            return d
        tbl.delete.side_effect = _delete
        return tbl

    db.client.table.side_effect = _table

    adapter._rollback_registration_rows(
        assignment_ids=["assign-1", "assign-2"],
        link_ids=["link-1"],
        document_ids=["doc-1"],
        submission_id="sub-1",
        project_id=PROJ_ID,
        team_id=TEAM_ID,
        registration_ids=["reg-1"],
        participant_ids=["part-1"],
    )

    table_order = [t[0] for t in delete_order]
    assert table_order.index("evaluator_assignments") < table_order.index("projects")
    assert table_order[:2] == ["evaluator_assignments", "evaluator_assignments"]


def test_unauthorized_evaluator_cannot_see_auto_assigned_project():
    lead_eval = {"id": LEAD_EVAL_ID, "profile_id": LEAD_PROFILE_ID, "designation": "Lead Evaluator"}
    other_eval = {"id": OTHER_EVAL_ID, "profile_id": OTHER_PROFILE_ID, "designation": "Guest Reviewer"}
    assignments = _FakeAssignmentsRepo(
        [
            {"id": "a1", "evaluator_id": LEAD_EVAL_ID, "project_id": PROJ_ID, "evaluation_level": "L1", "assignment_status": "assigned"},
            {"id": "a2", "evaluator_id": LEAD_EVAL_ID, "project_id": PROJ_ID, "evaluation_level": "L2", "assignment_status": "assigned"},
        ]
    )
    db = SimpleNamespace(
        client=object(),
        evaluators=SimpleNamespace(
            get_by_profile_id=lambda pid: lead_eval if pid == LEAD_PROFILE_ID else other_eval,
            list_all=lambda **_kw: [lead_eval, other_eval],
        ),
        evaluator_assignments=assignments,
        projects=SimpleNamespace(list_all=lambda **_kw: [{"id": PROJ_ID, "team_id": TEAM_ID}]),
        teams=SimpleNamespace(list_all=lambda **_kw: [{"id": TEAM_ID, "team_name": "AutoTeam"}]),
        project_submissions=SimpleNamespace(list_all=lambda **_kw: [{"project_id": PROJ_ID, "submission_status": "submitted"}]),
        domains=SimpleNamespace(list_all=lambda **_kw: []),
        profiles=SimpleNamespace(list_all=lambda **_kw: []),
        hackathons=SimpleNamespace(list_all=lambda **_kw: []),
        evaluations=SimpleNamespace(list_all=lambda **_kw: []),
        evaluation_correction_requests=SimpleNamespace(list_all=lambda **_kw: []),
        rankings=SimpleNamespace(list_all=lambda **_kw: []),
    )
    ev_adapter = EvaluatorSupabaseAdapter(db)

    lead_ctx = ev_adapter._build_scoped_context({"id": LEAD_PROFILE_ID, "role": "evaluator", "roles": ["evaluator"]})
    other_ctx = ev_adapter._build_scoped_context({"id": OTHER_PROFILE_ID, "role": "evaluator", "roles": ["evaluator"]})

    assert [t["id"] for t in lead_ctx["scoped_teams"]] == [TEAM_ID]
    assert other_ctx["scoped_teams"] == []
