"""
Offline unit tests for application-side fail-closed authorization guards
(`app/core/authorization.py`).

Verifies protections that compensate for Supabase Service Role Key bypassing RLS.
No live Supabase connection or SQL execution occurs.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from app.core.authorization import (
    assert_can_access_project_asset,
    assert_can_modify_evaluation,
    assert_evaluator_assigned_to_project,
    assert_evaluator_assigned_to_team,
    assert_participant_owns_project,
    assert_participant_owns_team,
    fail_closed_assignments_unconfigured,
    filter_projects_for_user,
    filter_teams_for_user,
)

ADMIN = {"id": "admin-1", "role": "admin", "roles": ["admin"]}
EVAL_A = {"id": "eval-a", "role": "evaluator", "roles": ["evaluator"]}
EVAL_B = {"id": "eval-b", "role": "evaluator", "roles": ["evaluator"]}
PART_1 = {"id": "part-1", "role": "participant", "roles": ["participant"]}
PART_2 = {"id": "part-2", "role": "participant", "roles": ["participant"]}
ROLELESS = {"id": "user-x", "role": "", "roles": []}


def test_unauthenticated_and_roleless_users_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        assert_participant_owns_team(None, "team-1", owned_team_ids={"team-1"})
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        assert_evaluator_assigned_to_project(
            ROLELESS, "proj-1", assigned_project_ids={"proj-1"}
        )
    assert exc.value.status_code == 403


def test_evaluator_cannot_access_unassigned_private_projects_or_assets() -> None:
    # Assigned evaluator allowed
    assert_evaluator_assigned_to_project(
        EVAL_A, "proj-1", assigned_project_ids={"proj-1"}
    )
    assert_evaluator_assigned_to_team(
        EVAL_A, "team-1", assigned_team_ids={"team-1"}
    )
    assert_can_access_project_asset(
        EVAL_A,
        project_id="proj-1",
        project_team_id="team-1",
        assigned_project_ids={"proj-1"},
        is_public=False,
    )

    # Unassigned evaluator strictly blocked (even if RLS were bypassed by service role)
    with pytest.raises(HTTPException) as exc:
        assert_evaluator_assigned_to_project(
            EVAL_B, "proj-1", assigned_project_ids={"proj-2"}
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        assert_evaluator_assigned_to_team(
            EVAL_B, "team-1", assigned_team_ids={"team-2"}
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        assert_can_access_project_asset(
            EVAL_B,
            project_id="proj-1",
            project_team_id="team-1",
            assigned_project_ids={"proj-2"},
            is_public=False,
        )
    assert exc.value.status_code == 403

    # Admin always allowed
    assert_evaluator_assigned_to_project(ADMIN, "proj-1", assigned_project_ids=set())
    assert_can_access_project_asset(
        ADMIN,
        project_id="proj-1",
        project_team_id="team-1",
        is_public=False,
    )


def test_participant_cannot_access_other_teams_data_or_private_assets() -> None:
    # Owning participant allowed
    assert_participant_owns_team(PART_1, "team-1", owned_team_ids={"team-1"})
    assert_participant_owns_project(
        PART_1, project_team_id="team-1", owned_team_ids={"team-1"}
    )
    assert_can_access_project_asset(
        PART_1,
        project_id="proj-1",
        project_team_id="team-1",
        owned_team_ids={"team-1"},
        is_public=False,
    )

    # Different participant strictly blocked
    with pytest.raises(HTTPException) as exc:
        assert_participant_owns_team(PART_2, "team-1", owned_team_ids={"team-2"})
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        assert_participant_owns_project(
            PART_2, project_team_id="team-1", owned_team_ids={"team-2"}
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        assert_can_access_project_asset(
            PART_2,
            project_id="proj-1",
            project_team_id="team-1",
            owned_team_ids={"team-2"},
            is_public=False,
        )
    assert exc.value.status_code == 403

    # Missing project_team_id fails closed for participants
    with pytest.raises(HTTPException) as exc:
        assert_participant_owns_project(
            PART_1, project_team_id=None, owned_team_ids={"team-1"}
        )
    assert exc.value.status_code == 403

    # Explicitly public assets remain readable
    assert_can_access_project_asset(
        PART_2,
        project_id="proj-1",
        project_team_id="team-1",
        owned_team_ids={"team-2"},
        is_public=True,
    )


def test_evaluation_modification_assignment_and_lock_checks() -> None:
    # Assigned evaluator can edit draft
    assert_can_modify_evaluation(
        EVAL_A,
        assigned_evaluator_user_id="eval-a",
        evaluation_status="draft",
    )

    # Different evaluator cannot edit another evaluator's evaluation
    with pytest.raises(HTTPException) as exc:
        assert_can_modify_evaluation(
            EVAL_B,
            assigned_evaluator_user_id="eval-a",
            evaluation_status="draft",
        )
    assert exc.value.status_code == 403

    # Finalized & correction_requested are locked even for assigned evaluator
    for locked_status in ("finalized", "correction_requested"):
        with pytest.raises(HTTPException) as exc:
            assert_can_modify_evaluation(
                EVAL_A,
                assigned_evaluator_user_id="eval-a",
                evaluation_status=locked_status,
            )
        assert exc.value.status_code == 409

        # Admin still blocked unless explicit admin override flag is passed
        with pytest.raises(HTTPException) as exc:
            assert_can_modify_evaluation(
                ADMIN,
                assigned_evaluator_user_id="eval-a",
                evaluation_status=locked_status,
            )
        assert exc.value.status_code == 409

    # Explicit admin reopen workflow allowed
    assert_can_modify_evaluation(
        ADMIN,
        assigned_evaluator_user_id="eval-a",
        evaluation_status="correction_requested",
        allow_admin_override_lock=True,
    )


def test_list_filters_and_fail_closed_resolver() -> None:
    teams = [{"id": "team-1"}, {"id": "team-2"}, {"id": "team-3"}]
    projects = [
        {"id": "proj-1", "team_id": "team-1"},
        {"id": "proj-2", "team_id": "team-2"},
        {"id": "proj-3", "team_id": "team-3"},
    ]

    assert [t["id"] for t in filter_teams_for_user(EVAL_A, teams, assigned_team_ids={"team-2"})] == [
        "team-2"
    ]
    assert [p["id"] for p in filter_projects_for_user(PART_1, projects, owned_team_ids={"team-1"})] == [
        "proj-1"
    ]
    assert len(filter_teams_for_user(ADMIN, teams)) == 3
    assert len(filter_projects_for_user(ADMIN, projects)) == 3

    with pytest.raises(HTTPException) as exc:
        fail_closed_assignments_unconfigured()
    assert exc.value.status_code == 503
