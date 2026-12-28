"""
Application-side fail-closed authorization guards for SA-ZVERSE-AI.

Why this module is critical:
- FastAPI connects to Supabase PostgreSQL using `SUPABASE_SERVICE_ROLE_KEY`,
  which **bypasses PostgreSQL Row Level Security (RLS)**.
- Therefore, RLS policies alone CANNOT protect backend API routes.
- These helpers enforce strict role, team-ownership, and evaluator-assignment
  checks in Python so:
    1. Evaluators CANNOT access unassigned private projects, files, links, or evaluations.
    2. Participants CANNOT read or modify another team's records, documents, or links.
    3. Finalized and correction-requested evaluations stay locked against ordinary edits.
    4. Every unconfigured teammate-schema lookup fails CLOSED (never allow-all).

Note: Does NOT query unconfirmed columns directly — callers pass resolved ID sets
fetched from the verified repository layer (once `schema_inspector_queries.sql` confirms
`evaluator_assignments`, `participants`, `project_documents`, and `project_links`).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Any

from fastapi import HTTPException, status

from app.services.team_membership import (
    MAX_ADDITIONAL_TEAM_MEMBERS,
    MAX_TEAM_SIZE,
    TEAM_FULL_ERROR_MESSAGE,
    TeamSizeLimitError,
    validate_team_size_inputs,
)

LOCKED_EVALUATION_STATUSES = {"finalized", "correction_requested"}


def _normalized_roles(user: dict[str, Any] | None) -> set[str]:
    if not user or not isinstance(user, dict):
        return set()
    roles: set[str] = set()
    primary = str(user.get("role") or "").strip().lower()
    if primary:
        roles.add(primary)
    for item in user.get("roles") or []:
        cleaned = str(item or "").strip().lower()
        if cleaned:
            roles.add(cleaned)
    return roles


def has_role(user: dict[str, Any] | None, *allowed_roles: str) -> bool:
    """Return True if the authenticated user holds at least one allowed role."""
    wanted = {r.strip().lower() for r in allowed_roles if r.strip()}
    return bool(_normalized_roles(user).intersection(wanted))


def is_admin(user: dict[str, Any] | None) -> bool:
    return has_role(user, "admin")


def assert_authenticated(user: dict[str, Any] | None) -> str:
    """Ensure a valid user dict with non-empty ID is present; return user ID."""
    user_id = str((user or {}).get("id") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


def assert_role(user: dict[str, Any] | None, *allowed_roles: str) -> None:
    assert_authenticated(user)
    if not has_role(user, *allowed_roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access denied. Required role: {', '.join(sorted(r.lower() for r in allowed_roles))}.",
        )


def assert_participant_owns_team(
    user: dict[str, Any] | None,
    team_id: str,
    *,
    owned_team_ids: Collection[str],
) -> None:
    """Allow Admin, or a Participant who belongs to `team_id` (fail-closed)."""
    assert_authenticated(user)
    if is_admin(user):
        return
    if not has_role(user, "participant"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Participant team membership is required.",
        )
    owned = {str(tid).strip() for tid in owned_team_ids if str(tid).strip()}
    if not str(team_id or "").strip() or str(team_id).strip() not in owned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access or modify another team's data.",
        )


def assert_participant_owns_project(
    user: dict[str, Any] | None,
    *,
    project_team_id: str | None,
    owned_team_ids: Collection[str],
) -> None:
    """Allow Admin, or a Participant whose team owns the project (fail-closed)."""
    assert_authenticated(user)
    if is_admin(user):
        return
    if not project_team_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project ownership could not be verified.",
        )
    assert_participant_owns_team(user, project_team_id, owned_team_ids=owned_team_ids)


def assert_evaluator_assigned_to_project(
    user: dict[str, Any] | None,
    project_id: str,
    *,
    assigned_project_ids: Collection[str],
) -> None:
    """
    Allow Admin, or an Evaluator explicitly assigned to `project_id`.
    Unassigned private projects are strictly denied (403) even though the backend
    uses privileged Supabase credentials that bypass RLS.
    """
    assert_authenticated(user)
    if is_admin(user):
        return
    if not has_role(user, "evaluator"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Assigned evaluator role is required.",
        )
    assigned = {str(pid).strip() for pid in assigned_project_ids if str(pid).strip()}
    if not str(project_id or "").strip() or str(project_id).strip() not in assigned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to evaluate or access this project.",
        )


def assert_evaluator_assigned_to_team(
    user: dict[str, Any] | None,
    team_id: str,
    *,
    assigned_team_ids: Collection[str],
) -> None:
    """Allow Admin, or an Evaluator explicitly assigned to a project belonging to `team_id`."""
    assert_authenticated(user)
    if is_admin(user):
        return
    if not has_role(user, "evaluator"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Assigned evaluator role is required.",
        )
    assigned = {str(tid).strip() for tid in assigned_team_ids if str(tid).strip()}
    if not str(team_id or "").strip() or str(team_id).strip() not in assigned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to access this team's submission.",
        )


def assert_can_access_project_asset(
    user: dict[str, Any] | None,
    *,
    project_id: str,
    project_team_id: str | None,
    owned_team_ids: Collection[str] = (),
    assigned_project_ids: Collection[str] = (),
    is_public: bool = False,
) -> None:
    """
    Application-side authorization guard for `project_documents`, `project_links`,
    and Google Drive demo videos — prevents broad `OR`-combined permissive RLS rules
    or service-role RLS bypass from leaking private project assets.
    """
    assert_authenticated(user)
    if is_admin(user):
        return

    if is_public:
        return

    roles = _normalized_roles(user)
    if "evaluator" in roles:
        assigned = {str(pid).strip() for pid in assigned_project_ids if str(pid).strip()}
        if str(project_id or "").strip() in assigned:
            return

    if "participant" in roles and project_team_id:
        owned = {str(tid).strip() for tid in owned_team_ids if str(tid).strip()}
        if str(project_team_id).strip() in owned:
            return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access this project's files or links.",
    )


def assert_can_modify_evaluation(
    user: dict[str, Any] | None,
    *,
    assigned_evaluator_user_id: str | None,
    evaluation_status: str | None,
    pending_correction_request: bool = False,
    allow_admin_override_lock: bool = False,
) -> None:
    """
    Ensure only the assigned evaluator (or Admin) can edit an evaluation, and
    enforce finalization / correction-request locks.

    Supports BOTH schemas:
    - Legacy schema: `evaluations.status == "correction_requested"`.
    - Teammate schema: `evaluations.evaluation_status` is strictly `"draft"` or
      `"finalized"`, while pending correction requests live in
      `evaluation_correction_requests` with status `"pending"`.
    """
    user_id = assert_authenticated(user)
    admin_user = is_admin(user)

    if not admin_user:
        if not has_role(user, "evaluator"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied. Assigned evaluator role is required.",
            )
        if not assigned_evaluator_user_id or str(assigned_evaluator_user_id).strip() != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You cannot modify an evaluation assigned to another evaluator.",
            )

    normalized_status = str(evaluation_status or "").strip().lower()
    is_locked = (normalized_status in LOCKED_EVALUATION_STATUSES) or bool(
        pending_correction_request
    )
    if is_locked and not (admin_user and allow_admin_override_lock):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Evaluation is locked (finalized or pending admin approval for correction)."
            ),
        )


def filter_teams_for_user(
    user: dict[str, Any] | None,
    teams: list[dict[str, Any]],
    *,
    owned_team_ids: Collection[str] = (),
    assigned_team_ids: Collection[str] = (),
    team_id_key: str = "id",
) -> list[dict[str, Any]]:
    """Return only teams the user is authorized to view (fail-closed)."""
    assert_authenticated(user)
    if is_admin(user):
        return list(teams)

    allowed: set[str] = set()
    roles = _normalized_roles(user)
    if "evaluator" in roles:
        allowed.update(str(tid).strip() for tid in assigned_team_ids if str(tid).strip())
    if "participant" in roles:
        allowed.update(str(tid).strip() for tid in owned_team_ids if str(tid).strip())

    return [t for t in teams if str(t.get(team_id_key) or "").strip() in allowed]


def filter_projects_for_user(
    user: dict[str, Any] | None,
    projects: list[dict[str, Any]],
    *,
    owned_team_ids: Collection[str] = (),
    assigned_project_ids: Collection[str] = (),
    project_id_key: str = "id",
    team_id_key: str = "team_id",
) -> list[dict[str, Any]]:
    """Return only projects the user is authorized to view (fail-closed)."""
    assert_authenticated(user)
    if is_admin(user):
        return list(projects)

    roles = _normalized_roles(user)
    assigned = {str(pid).strip() for pid in assigned_project_ids if str(pid).strip()}
    owned = {str(tid).strip() for tid in owned_team_ids if str(tid).strip()}

    filtered: list[dict[str, Any]] = []
    for project in projects:
        pid = str(project.get(project_id_key) or "").strip()
        tid = str(project.get(team_id_key) or "").strip()
        if "evaluator" in roles and pid in assigned:
            filtered.append(project)
        elif "participant" in roles and tid in owned:
            filtered.append(project)
    return filtered


def fail_closed_assignments_unconfigured() -> set[str]:
    """
    Placeholder resolver for `AUTH_MODE=supabase` before `evaluator_assignments`
    columns are confirmed via read-only SQL inspection. Fails CLOSED with 503.
    """
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(
            "Evaluator assignment authorization cannot run until `evaluator_assignments` "
            "schema columns are verified."
        ),
    )


def assert_legacy_auth_endpoint_enabled(settings: Any) -> None:
    """Disable legacy custom-password auth endpoints when `AUTH_MODE=supabase`."""
    if str(getattr(settings, "auth_mode", "legacy") or "legacy").strip().lower() == "supabase":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=(
                "This legacy authentication endpoint is disabled when AUTH_MODE=supabase. "
                "Authenticate directly with Supabase Auth."
            ),
        )


def assert_supabase_schema_ready(
    settings: Any,
    *,
    feature: str,
    unconfirmed_tables: Collection[str],
) -> None:
    """
    Fail closed with HTTP 503 in `AUTH_MODE=supabase` whenever an endpoint relies
    on teammate tables/columns whose exact schema has not yet been confirmed via
    `app/repositories/schema_inspector_queries.sql`.
    """
    if str(getattr(settings, "auth_mode", "legacy") or "legacy").strip().lower() != "supabase":
        return
    tables_text = ", ".join(sorted(set(unconfirmed_tables)))
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(
            f"{feature} is temporarily disabled in AUTH_MODE=supabase until read-only "
            f"schema inspection confirms table(s): {tables_text}. "
            "Run app/repositories/schema_inspector_queries.sql first."
        ),
    )


def assert_team_size_within_limit(
    *,
    team_size: int | None = None,
    additional_members_count: int = 0,
    http_status: int = status.HTTP_422_UNPROCESSABLE_CONTENT,
) -> int:
    """Validate that team size is strictly 1 or 2 participants including the leader."""
    try:
        return validate_team_size_inputs(
            team_size=team_size,
            additional_members_count=additional_members_count,
        )
    except TeamSizeLimitError as exc:
        raise HTTPException(status_code=http_status, detail=str(exc)) from exc


def assert_can_add_team_member(
    *,
    current_member_count_excluding_leader: int,
    leader_id: str = "",
    leader_email: str = "",
    candidate_user_id: str = "",
    candidate_email: str = "",
    existing_member_user_ids: Collection[str] = (),
    existing_member_emails: Collection[str] = (),
) -> None:
    """
    Fail-closed guard ensuring adding a member never exceeds MAX_TEAM_SIZE (2 total,
    including the leader) and never creates duplicate memberships.
    """
    if current_member_count_excluding_leader < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid team member count.",
        )

    norm_leader_id = str(leader_id or "").strip()
    norm_candidate_id = str(candidate_user_id or "").strip()
    norm_leader_email = str(leader_email or "").strip().lower()
    norm_candidate_email = str(candidate_email or "").strip().lower()

    if norm_candidate_id and norm_leader_id and norm_candidate_id == norm_leader_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The team leader is already a member of this team.",
        )
    if norm_candidate_email and norm_leader_email and norm_candidate_email == norm_leader_email:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The team leader is already a member of this team.",
        )

    existing_ids = {str(uid).strip() for uid in existing_member_user_ids if str(uid).strip()}
    existing_emails = {
        str(email).strip().lower() for email in existing_member_emails if str(email).strip()
    }
    if (norm_candidate_id and norm_candidate_id in existing_ids) or (
        norm_candidate_email and norm_candidate_email in existing_emails
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This participant is already a member of the team.",
        )

    if (
        current_member_count_excluding_leader >= MAX_ADDITIONAL_TEAM_MEMBERS
        or (1 + current_member_count_excluding_leader) >= MAX_TEAM_SIZE
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=TEAM_FULL_ERROR_MESSAGE,
        )


def assert_can_accept_team_invitation(
    user: dict[str, Any] | None,
    *,
    invitation_status: str,
    current_total_members: int,
    invited_user_id: str | None = None,
    invited_email: str | None = None,
    is_expired: bool = False,
    leader_id: str = "",
    leader_email: str = "",
    existing_member_user_ids: Collection[str] = (),
    existing_member_emails: Collection[str] = (),
) -> None:
    """
    Fail-closed authorization + team-size guard for accepting a team invitation.
    Counts the leader inside `current_total_members` (max 2 total).
    """
    user_id = assert_authenticated(user)
    admin_user = is_admin(user)

    if not admin_user and not has_role(user, "participant"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. Participant role is required to accept team invitations.",
        )

    user_email = str((user or {}).get("email") or "").strip().lower()
    norm_invited_id = str(invited_user_id or "").strip()
    norm_invited_email = str(invited_email or "").strip().lower()

    if not admin_user:
        if not norm_invited_id and not norm_invited_email:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invitation recipient could not be verified.",
            )
        id_matches = bool(norm_invited_id and norm_invited_id == user_id)
        email_matches = bool(norm_invited_email and user_email and norm_invited_email == user_email)
        if not (id_matches or email_matches):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to accept another participant's invitation.",
            )

    norm_status = str(invitation_status or "").strip().lower()
    if norm_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invitation can no longer be accepted (status: {norm_status or 'unknown'}).",
        )

    if is_expired:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This team invitation has expired.",
        )

    if current_total_members < 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Team membership state is invalid; cannot accept invitation.",
        )

    candidate_id = norm_invited_id if admin_user and norm_invited_id else user_id
    candidate_email = norm_invited_email if admin_user and norm_invited_email else user_email

    assert_can_add_team_member(
        current_member_count_excluding_leader=max(0, current_total_members - 1),
        leader_id=leader_id,
        leader_email=leader_email,
        candidate_user_id=candidate_id,
        candidate_email=candidate_email,
        existing_member_user_ids=existing_member_user_ids,
        existing_member_emails=existing_member_emails,
    )
