"""
Database access layer for the teammate's Supabase PostgreSQL schema
(target project ref: avjezfukuimxmjibcwaw — NOT connected yet).

ALL 26 base tables from migrations `001_initial_schema.sql` through
`018_generate_rankings.sql` in `SA_ZVERSE_SUPABASE.zip`, plus the 2 additive
tables and columns from `migrations/019_backend_compatibility.sql` (`domains`,
`ranking_audit_history`, and additive columns on `profiles`, `teams`,
`projects`, `project_submissions`, `rankings` — 28 tables total), are mapped
verbatim. Zero guessed columns exist anywhere in this module.

Key invariants:
- `fetch_all_rows()` uses `.range()` pagination to avoid PostgREST's 1,000-row cap.
- `TeamMembersRepository.add_member()` enforces MAX_TEAM_SIZE = 2 and duplicate
  participant protection under a per-team in-process lock + post-insert rollback
  (complementing PostgreSQL trigger `004_team_size.sql: check_team_size()`).
- `EvaluationsRepository` enforces `draft` | `finalized` (never legacy `correction_requested`).
- `TeamInvitationsRepository` matches migration `003` verbatim (NO `expires_at` column).
- `user_roles.user_id` is PRIMARY KEY (strictly 1 role row per user).
"""

from __future__ import annotations

from typing import Any

from app.services.team_membership import (
    MAX_TEAM_SIZE,
    TEAM_FULL_ERROR_MESSAGE,
    TeamSizeLimitError,
    team_mutation_lock,
)

# Confirmed CHECK / enum values from migrations 002–018:
CONFIRMED_ACCOUNT_STATUSES: tuple[str, ...] = ("active", "inactive")
CONFIRMED_APP_ROLES: tuple[str, ...] = ("participant", "evaluator", "admin")
CONFIRMED_TEAM_MEMBER_ROLES: tuple[str, ...] = ("leader", "member")
CONFIRMED_INVITATION_STATUSES: tuple[str, ...] = (
    "pending",
    "accepted",
    "declined",
    "cancelled",
)
CONFIRMED_REGISTRATION_STATUSES: tuple[str, ...] = ("pending", "confirmed", "cancelled")
CONFIRMED_HACKATHON_STATUSES: tuple[str, ...] = (
    "draft",
    "registration_open",
    "registration_closed",
    "in_progress",
    "completed",
)
ALLOWED_ADMIN_REGISTRATION_STATUSES: tuple[str, ...] = (
    "draft",
    "registration_open",
    "registration_closed",
)
CONFIRMED_SUBMISSION_STATUSES: tuple[str, ...] = (
    "draft",
    "submitted",
    "under_review",
    "evaluated",
)
CONFIRMED_DOCUMENT_TYPES: tuple[str, ...] = ("abstract", "ppt", "report", "other")
CONFIRMED_LINK_TYPES: tuple[str, ...] = ("github", "demo", "website", "other")
CONFIRMED_EVALUATION_LEVELS: tuple[str, ...] = ("L1", "L2")
CONFIRMED_ASSIGNMENT_STATUSES: tuple[str, ...] = ("assigned", "in_progress", "completed")
CONFIRMED_RUBRIC_APPROVAL_STATUSES: tuple[str, ...] = ("proposed", "approved", "retired")
CONFIRMED_EVALUATION_STATUSES: tuple[str, ...] = ("draft", "finalized")
CONFIRMED_CORRECTION_REQUEST_STATUSES: tuple[str, ...] = ("pending", "approved", "rejected")
CONFIRMED_CORRECTION_HISTORY_ACTIONS: tuple[str, ...] = (
    "requested",
    "approved",
    "rejected",
    "reopened",
    "refinalized",
)
CONFIRMED_NOTIFICATION_TYPES: tuple[str, ...] = (
    "general",
    "submission",
    "evaluation",
    "ranking",
    "system",
)
CONFIRMED_ANNOUNCEMENT_AUDIENCES: tuple[str, ...] = (
    "all",
    "participants",
    "evaluators",
    "admins",
)
CONFIRMED_ANNOUNCEMENT_STATUSES: tuple[str, ...] = ("draft", "published", "archived")
CONFIRMED_COPY_STATUSES: tuple[str, ...] = ("none", "submitted", "copied", "failed")
CONFIRMED_RANKING_AUDIT_ACTIONS: tuple[str, ...] = (
    "generated",
    "manual_adjustment",
    "submitted_to_admin",
)
# Additive Migration 025 schema contract (NOT assumed applied on live DB yet).
# Do not add these to CONFIRMED_TABLE_COLUMNS["rankings"] select lists until
# Migration 025 is applied, so unmigrated live reads do not fail with 42703.
MIGRATION_025_RANKING_COLUMNS: tuple[str, ...] = (
    "admin_review_status",
    "admin_reviewed_by",
    "admin_review_note",
    "admin_reviewed_at",
    "published_at",
    "published_by",
)
MIGRATION_025_RANKING_REVIEW_STATUSES: tuple[str, ...] = (
    "pending",
    "approved",
    "rejected",
    "published",
)
MIGRATION_025_RANKING_AUDIT_ACTIONS: tuple[str, ...] = (
    "generated",
    "manual_adjustment",
    "submitted_to_admin",
    "approved",
    "rejected",
    "published",
)
CONFIRMED_SIGNUP_TRIGGER_BEHAVIOR = "auto_creates_profile_and_assigns_participant_role"

_DB_LEVEL_TO_UI = {"L1": "LEVEL_1", "L2": "LEVEL_2"}
_UI_LEVEL_TO_DB = {"LEVEL_1": "L1", "LEVEL_2": "L2", "L1": "L1", "L2": "L2"}


def map_db_level_to_ui(level: str) -> str:
    """Map teammate DB evaluation level (`L1`/`L2`) to frontend label (`LEVEL_1`/`LEVEL_2`)."""
    cleaned = str(level or "").strip().upper()
    if cleaned not in _DB_LEVEL_TO_UI:
        raise ValueError(f"Unsupported evaluation level '{level}'. Expected L1 or L2.")
    return _DB_LEVEL_TO_UI[cleaned]


def map_ui_level_to_db(level: str) -> str:
    """Map frontend evaluation level (`LEVEL_1`/`LEVEL_2`/`L1`/`L2`) to DB enum (`L1`/`L2`)."""
    cleaned = str(level or "").strip().upper()
    if cleaned not in _UI_LEVEL_TO_DB:
        raise ValueError(
            f"Unsupported evaluation level '{level}'. Expected L1, L2, LEVEL_1, or LEVEL_2."
        )
    return _UI_LEVEL_TO_DB[cleaned]


def _check_enum(field_label: str, value: str, allowed: tuple[str, ...]) -> str:
    cleaned = str(value or "").strip().lower()
    if cleaned not in allowed:
        raise ValueError(
            f"Invalid {field_label} '{value}'. Allowed values: {', '.join(allowed)}."
        )
    return cleaned


def validate_evaluation_status(value: str) -> str:
    """Validate `evaluations.evaluation_status` (`draft` | `finalized`)."""
    return _check_enum("evaluation_status", value, CONFIRMED_EVALUATION_STATUSES)


def validate_correction_request_status(value: str) -> str:
    """Validate `evaluation_correction_requests.status` (`pending` | `approved` | `rejected`)."""
    return _check_enum(
        "correction request status", value, CONFIRMED_CORRECTION_REQUEST_STATUSES
    )


def validate_team_member_role(value: str) -> str:
    """Validate `team_members.member_role` (`leader` | `member`)."""
    return _check_enum("member_role", value, CONFIRMED_TEAM_MEMBER_ROLES)


def is_protected_ranking_row(row: dict[str, Any]) -> bool:
    """
    Mirror migration `019: prevent_protected_ranking_delete()` verbatim:
    a ranking row is protected if it has a manual `final_rank`, any non-NULL
    `manual_adjustment_reason` (including empty string), or `submitted_to_admin = true`.
    """
    return (
        row.get("final_rank") is not None
        or row.get("manual_adjustment_reason") is not None
        or bool(row.get("submitted_to_admin"))
    )


# Exact columns verified verbatim from migrations 001–018 + 019_backend_compatibility.sql:
CONFIRMED_TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "domains": ("id", "name", "description", "is_active", "created_at"),
    "profiles": (
        "id",
        "full_name",
        "account_status",
        "accepted_terms",
        "accepted_at",
        "created_at",
        "updated_at",
    ),
    "user_roles": ("user_id", "role", "created_at"),
    "participant_usernames": ("user_id", "username", "created_at"),
    "participants": ("id", "profile_id", "phone", "created_at", "updated_at"),
    "teams": (
        "id",
        "team_name",
        "college_name",
        "department",
        "registration_code",
        "created_at",
        "updated_at",
    ),
    "team_members": ("team_id", "participant_id", "member_role", "joined_at"),
    "team_invitations": (
        "id",
        "team_id",
        "participant_id",
        "status",
        "created_at",
        "responded_at",
    ),
    "participant_registrations": (
        "id",
        "participant_id",
        "status",
        "registered_at",
        "updated_at",
    ),
    "hackathons": (
        "id",
        "hackathon_name",
        "description",
        "registration_start",
        "registration_end",
        "event_start",
        "event_end",
        "max_team_size",
        "status",
        "created_at",
        "updated_at",
    ),
    "projects": (
        "id",
        "team_id",
        "hackathon_id",
        "domain_id",
        "project_title",
        "description",
        "problem_statement",
        "objectives",
        "solution",
        "tech_stack",
        "ai_tools",
        "created_at",
        "updated_at",
    ),
    "project_submissions": (
        "id",
        "project_id",
        "video_url",
        "video_file_id",
        "source_video_url",
        "copied_file_id",
        "copied_file_url",
        "copied_file_name",
        "copied_at",
        "copy_status",
        "drive_folder_url",
        "drive_folder_id",
        "drive_folder_name",
        "drive_folder_checklist",
        "drive_folder_verified_at",
        "submission_status",
        "submitted_at",
        "created_at",
        "updated_at",
    ),
    "project_documents": ("id", "project_id", "document_type", "document_url", "created_at"),
    "project_links": ("id", "project_id", "link_type", "link_url", "created_at"),
    "project_versions": (
        "id",
        "submission_id",
        "version_number",
        "video_url",
        "snapshot",
        "created_at",
    ),
    "evaluators": ("id", "profile_id", "designation", "organization", "created_at", "updated_at"),
    "evaluator_assignments": (
        "id",
        "evaluator_id",
        "project_id",
        "evaluation_level",
        "assignment_status",
        "assigned_at",
        "completed_at",
    ),
    "rubric_versions": ("id", "version_number", "rubric_name", "approval_status", "created_at"),
    "evaluation_criteria": (
        "id",
        "rubric_version_id",
        "criterion_name",
        "description",
        "max_marks",
        "display_order",
    ),
    "evaluations": (
        "id",
        "assignment_id",
        "rubric_version_id",
        "evaluation_status",
        "total_score",
        "finalized_at",
        "created_at",
        "updated_at",
    ),
    "evaluation_scores": (
        "id",
        "evaluation_id",
        "rubric_version_id",
        "criterion_id",
        "max_marks",
        "score",
        "created_at",
    ),
    "evaluation_comments": ("id", "evaluation_id", "comment_text", "created_at"),
    "evaluation_history": (
        "id",
        "evaluation_id",
        "action",
        "previous_data",
        "new_data",
        "created_at",
    ),
    "evaluation_correction_requests": (
        "id",
        "evaluation_id",
        "requested_by",
        "reason",
        "status",
        "reviewed_by",
        "review_notes",
        "created_at",
        "reviewed_at",
    ),
    "evaluation_correction_history": (
        "id",
        "correction_request_id",
        "evaluation_id",
        "action",
        "performed_by",
        "previous_data",
        "new_data",
        "created_at",
    ),
    "notifications": (
        "id",
        "user_id",
        "title",
        "message",
        "notification_type",
        "related_entity_type",
        "related_entity_id",
        "is_read",
        "read_at",
        "created_at",
    ),
    "announcements": (
        "id",
        "title",
        "message",
        "target_audience",
        "announcement_status",
        "created_by",
        "published_at",
        "created_at",
        "updated_at",
    ),
    "rankings": (
        "id",
        "hackathon_id",
        "project_id",
        "evaluation_id",
        "rank_position",
        "final_rank",
        "total_score",
        "score_15_marks",
        "score_10_marks",
        "presentation_score",
        "manual_adjustment_reason",
        "submitted_to_admin",
        "submission_note",
        "created_at",
        "updated_at",
    ),
    "ranking_audit_history": (
        "id",
        "ranking_id",
        "project_id",
        "action",
        "actor_id",
        "previous_rank",
        "new_rank",
        "reason",
        "created_at",
    ),
}

# Retained as empty tuple for backwards compatibility with older callers/tests:
UNCONFIRMED_TABLES: tuple[str, ...] = ()

# Genuine schema gaps vs legacy FastAPI features remaining after migration 019:
SCHEMA_GAPS_VS_LEGACY: dict[str, str] = {
    "teams.stage_status": "No `stage_status` column on `teams` (migration 019 adds `registration_code` only).",
    "team_invitations.expires_at": "No `expires_at` column on `team_invitations` (uses status, created_at, responded_at).",
    "project_documents.document_type": "CHECK constraint allows ('abstract','ppt','report','other'); `'architecture'` is not yet allowed.",
    "rubric_criterion_4": "Migration 008 uses 'Tool Integration and Action' (order 3); seed/002 uses 'Tool Integration and Ranking' (order 4).",
}


class SchemaVerificationRequired(NotImplementedError):
    """Kept for backwards compatibility if a caller references unmapped future tables."""

    def __init__(self, table_name: str, detail: str = "") -> None:
        message = f"Table '{table_name}' schema mapping is not available."
        if detail:
            message = f"{message} ({detail})"
        super().__init__(message)
        self.table_name = table_name


def _select_clause(table_name: str) -> str:
    return ", ".join(CONFIRMED_TABLE_COLUMNS[table_name])


def _filter_confirmed_payload(table_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = set(CONFIRMED_TABLE_COLUMNS[table_name])
    unexpected = sorted(set(payload.keys()) - allowed)
    if unexpected:
        raise ValueError(
            f"Unconfirmed column(s) for '{table_name}': {', '.join(unexpected)}."
        )
    return dict(payload)


def fetch_all_rows(
    client: Any,
    table_name: str,
    columns: str = "*",
    *,
    order_by: str | None = None,
    page_size: int = 500,
    filters: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Fetch all matching rows using PostgREST `.range(start, end)` pagination so
    tables exceeding 1,000 rows (e.g. team_members / evaluation_scores) never truncate.
    """
    if page_size < 1:
        raise ValueError("page_size must be >= 1.")

    results: list[dict[str, Any]] = []
    start = 0
    while True:
        query = client.table(table_name).select(columns)
        if filters:
            for col, val in filters.items():
                query = query.eq(col, val)
        if order_by:
            query = query.order(order_by)
        query = query.range(start, start + page_size - 1)
        batch = query.execute().data or []
        results.extend(batch)
        if len(batch) < page_size:
            break
        start += page_size
    return results


class _BaseConfirmedRepository:
    table_name: str

    def __init__(self, client: Any) -> None:
        self.client = client

    @property
    def _cols(self) -> str:
        return _select_clause(self.table_name)

    def _clean(self, payload: dict[str, Any]) -> dict[str, Any]:
        return _filter_confirmed_payload(self.table_name, payload)

    def _get_one(self, column: str, value: Any) -> dict[str, Any] | None:
        res = (
            self.client.table(self.table_name)
            .select(self._cols)
            .eq(column, value)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def _list_eq(self, column: str, value: Any, *, order_by: str | None = None) -> list[dict[str, Any]]:
        query = self.client.table(self.table_name).select(self._cols).eq(column, value)
        if order_by:
            query = query.order(order_by)
        return query.execute().data or []

    def _insert(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        clean = self._clean(payload)
        res = self.client.table(self.table_name).insert(clean).execute()
        return res.data[0] if res.data else None

    def _update_eq(
        self, column: str, value: Any, updates: dict[str, Any]
    ) -> dict[str, Any] | None:
        clean = self._clean(updates)
        res = self.client.table(self.table_name).update(clean).eq(column, value).execute()
        return res.data[0] if res.data else None


class DomainsRepository(_BaseConfirmedRepository):
    table_name = "domains"

    def get_by_id(self, domain_id: str) -> dict[str, Any] | None:
        return self._get_one("id", domain_id)

    def get_by_name(self, name: str) -> dict[str, Any] | None:
        return self._get_one("name", name)

    def list_all(self, *, active_only: bool = False, page_size: int = 500) -> list[dict[str, Any]]:
        filters = {"is_active": True} if active_only else None
        return fetch_all_rows(
            self.client,
            self.table_name,
            self._cols,
            order_by="name",
            page_size=page_size,
            filters=filters,
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)

    def update(self, domain_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        return self._update_eq("id", domain_id, updates)


class ProfilesRepository(_BaseConfirmedRepository):
    table_name = "profiles"

    def get_by_id(self, user_id: str) -> dict[str, Any] | None:
        return self._get_one("id", user_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def update_profile(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        if "account_status" in updates:
            updates = {
                **updates,
                "account_status": _check_enum(
                    "account_status", str(updates["account_status"]), CONFIRMED_ACCOUNT_STATUSES
                ),
            }
        return self._update_eq("id", user_id, updates)


class UserRolesRepository(_BaseConfirmedRepository):
    table_name = "user_roles"

    def list_for_user(self, user_id: str) -> list[dict[str, Any]]:
        return self._list_eq("user_id", user_id)

    def get_roles_for_user(self, user_id: str) -> list[str]:
        return [
            str(row.get("role") or "").strip().lower()
            for row in self.list_for_user(user_id)
            if str(row.get("role") or "").strip()
        ]


class ParticipantUsernamesRepository(_BaseConfirmedRepository):
    table_name = "participant_usernames"

    def get_by_user_id(self, user_id: str) -> dict[str, Any] | None:
        return self._get_one("user_id", user_id)

    def get_by_username_ci(self, username: str) -> dict[str, Any] | None:
        cleaned = str(username or "").strip()
        if not cleaned:
            return None
        # Escape SQL LIKE wildcards (`\`, `%`, `_`) so usernames such as `a_b`
        # never match `axb` in `.ilike()`. Also verify exact lowercase equality.
        escaped = (
            cleaned.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        resp = (
            self.client.table(self.table_name)
            .select(self._cols)
            .ilike("username", escaped)
            .limit(50)
            .execute()
        )
        target_lower = cleaned.lower()
        for row in resp.data or []:
            if str(row.get("username") or "").lower() == target_lower:
                return row
        return None

    def create(self, user_id: str, username: str) -> dict[str, Any] | None:
        return self._insert({"user_id": user_id, "username": username.strip()})


class ParticipantsRepository(_BaseConfirmedRepository):
    table_name = "participants"

    def get_by_id(self, participant_id: str) -> dict[str, Any] | None:
        return self._get_one("id", participant_id)

    def get_by_profile_id(self, profile_id: str) -> dict[str, Any] | None:
        return self._get_one("profile_id", profile_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)

    def update(self, participant_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        return self._update_eq("id", participant_id, updates)


class ParticipantRegistrationsRepository(_BaseConfirmedRepository):
    table_name = "participant_registrations"

    def get_by_participant(self, participant_id: str) -> dict[str, Any] | None:
        return self._get_one("participant_id", participant_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client,
            self.table_name,
            self._cols,
            order_by="registered_at",
            page_size=page_size,
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "status" in payload:
            payload = {
                **payload,
                "status": _check_enum(
                    "registration status",
                    str(payload["status"]),
                    CONFIRMED_REGISTRATION_STATUSES,
                ),
            }
        return self._insert(payload)

    def update_status(self, registration_id: str, status_value: str) -> dict[str, Any] | None:
        return self._update_eq(
            "id",
            registration_id,
            {
                "status": _check_enum(
                    "registration status", status_value, CONFIRMED_REGISTRATION_STATUSES
                )
            },
        )


class TeamsRepository(_BaseConfirmedRepository):
    table_name = "teams"

    def get_by_id(self, team_id: str) -> dict[str, Any] | None:
        return self._get_one("id", team_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)

    def update(self, team_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        return self._update_eq("id", team_id, updates)


class TeamMembersRepository(_BaseConfirmedRepository):
    table_name = "team_members"

    def list_for_team(self, team_id: str) -> list[dict[str, Any]]:
        return self._list_eq("team_id", team_id)

    def list_for_participant(self, participant_id: str) -> list[dict[str, Any]]:
        return self._list_eq("participant_id", participant_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="joined_at", page_size=page_size
        )

    def count_for_team(self, team_id: str) -> int:
        return len(self.list_for_team(team_id))

    def get_team_ids_for_participant(self, participant_id: str) -> set[str]:
        return {
            str(row.get("team_id") or "").strip()
            for row in self.list_for_participant(participant_id)
            if str(row.get("team_id") or "").strip()
        }

    def add_member(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """
        Insert a member into `public.team_members`, strictly enforcing max 2
        participants per team and `member_role IN ('leader', 'member')` under a
        per-team lock + post-insert rollback (complementing DB trigger `004`).
        """
        clean = self._clean(payload)
        team_id = str(clean.get("team_id") or "").strip()
        participant_id = str(clean.get("participant_id") or "").strip()
        if not team_id:
            raise ValueError("team_id is required when adding a team member.")
        if not participant_id:
            raise ValueError("participant_id is required when adding a team member.")
        if "member_role" in clean:
            clean["member_role"] = validate_team_member_role(str(clean["member_role"]))

        with team_mutation_lock(team_id):
            existing = self.list_for_team(team_id)
            existing_ids = {
                str(row.get("participant_id") or "").strip()
                for row in existing
                if row.get("participant_id")
            }
            if participant_id in existing_ids:
                raise TeamSizeLimitError("This participant is already a member of the team.")
            if len(existing) >= MAX_TEAM_SIZE:
                raise TeamSizeLimitError(TEAM_FULL_ERROR_MESSAGE)
            if clean.get("member_role") == "leader" and any(
                str(row.get("member_role") or "").lower() == "leader" for row in existing
            ):
                raise TeamSizeLimitError("This team already has a leader.")

            res = self.client.table(self.table_name).insert(clean).execute()
            inserted = res.data[0] if res.data else None

            after = self.list_for_team(team_id)
            if len(after) > MAX_TEAM_SIZE:
                (
                    self.client.table(self.table_name)
                    .delete()
                    .eq("team_id", team_id)
                    .eq("participant_id", participant_id)
                    .execute()
                )
                raise TeamSizeLimitError(TEAM_FULL_ERROR_MESSAGE)

            return inserted


class TeamInvitationsRepository(_BaseConfirmedRepository):
    table_name = "team_invitations"

    def get_by_id(self, invitation_id: str) -> dict[str, Any] | None:
        return self._get_one("id", invitation_id)

    def list_for_team(self, team_id: str) -> list[dict[str, Any]]:
        return self._list_eq("team_id", team_id, order_by="created_at")

    def list_for_participant(self, participant_id: str) -> list[dict[str, Any]]:
        return self._list_eq("participant_id", participant_id, order_by="created_at")

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "status" in payload:
            payload = {
                **payload,
                "status": _check_enum(
                    "invitation status", str(payload["status"]), CONFIRMED_INVITATION_STATUSES
                ),
            }
        return self._insert(payload)

    def update_status(
        self, invitation_id: str, status_value: str, *, responded_at: str | None = None
    ) -> dict[str, Any] | None:
        updates: dict[str, Any] = {
            "status": _check_enum(
                "invitation status", status_value, CONFIRMED_INVITATION_STATUSES
            )
        }
        if responded_at is not None:
            updates["responded_at"] = responded_at
        return self._update_eq("id", invitation_id, updates)


class HackathonsRepository(_BaseConfirmedRepository):
    table_name = "hackathons"

    def get_by_id(self, hackathon_id: str) -> dict[str, Any] | None:
        return self._get_one("id", hackathon_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def update_registration_status(
        self,
        hackathon_id: str,
        *,
        status: str,
        updated_at: str,
    ) -> dict[str, Any] | None:
        """
        Update ONLY `status` and `updated_at` on the specified hackathon record.
        Preserves `max_team_size`, `registration_start`, `registration_end`, and
        all other hackathon configuration columns.
        """
        normalized = _check_enum(
            "status", status, ALLOWED_ADMIN_REGISTRATION_STATUSES
        )
        return self._update_eq(
            "id",
            hackathon_id,
            {"status": normalized, "updated_at": updated_at},
        )


class ProjectsRepository(_BaseConfirmedRepository):
    table_name = "projects"

    def get_by_id(self, project_id: str) -> dict[str, Any] | None:
        return self._get_one("id", project_id)

    def get_by_team(self, team_id: str) -> dict[str, Any] | None:
        return self._get_one("team_id", team_id)

    def list_all(
        self,
        *,
        hackathon_id: str | None = None,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        filters = {"hackathon_id": hackathon_id} if hackathon_id else None
        return fetch_all_rows(
            self.client,
            self.table_name,
            self._cols,
            order_by="created_at",
            page_size=page_size,
            filters=filters,
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)

    def update(self, project_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        return self._update_eq("id", project_id, updates)


class ProjectSubmissionsRepository(_BaseConfirmedRepository):
    table_name = "project_submissions"

    def get_by_id(self, submission_id: str) -> dict[str, Any] | None:
        return self._get_one("id", submission_id)

    def get_by_project(self, project_id: str) -> dict[str, Any] | None:
        return self._get_one("project_id", project_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "submission_status" in payload:
            payload = {
                **payload,
                "submission_status": _check_enum(
                    "submission_status",
                    str(payload["submission_status"]),
                    CONFIRMED_SUBMISSION_STATUSES,
                ),
            }
        if "copy_status" in payload:
            payload = {
                **payload,
                "copy_status": _check_enum(
                    "copy_status",
                    str(payload["copy_status"]),
                    CONFIRMED_COPY_STATUSES,
                ),
            }
        return self._insert(payload)

    def update_video(self, row: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any] | None:
        # Compare the lifecycle state at write time as well as when reading the form.
        query = (self.client.table(self.table_name).update(self._clean(updates))
                 .eq("id", row["id"]).eq("submission_status", row["submission_status"]))
        if row["submission_status"] != "draft" or updates.get("submission_status") == "submitted":
            # Bind the final write to the exact video checked before the network call.
            query = query.eq("source_video_url", row["source_video_url"])
        result = query.execute()
        return result.data[0] if result.data else None

    def update(self, submission_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        if "submission_status" in updates:
            updates = {
                **updates,
                "submission_status": _check_enum(
                    "submission_status",
                    str(updates["submission_status"]),
                    CONFIRMED_SUBMISSION_STATUSES,
                ),
            }
        if "copy_status" in updates:
            updates = {
                **updates,
                "copy_status": _check_enum(
                    "copy_status",
                    str(updates["copy_status"]),
                    CONFIRMED_COPY_STATUSES,
                ),
            }
        return self._update_eq("id", submission_id, updates)


class ProjectDocumentsRepository(_BaseConfirmedRepository):
    table_name = "project_documents"

    def list_for_project(self, project_id: str) -> list[dict[str, Any]]:
        return self._list_eq("project_id", project_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        payload = {
            **payload,
            "document_type": _check_enum(
                "document_type", str(payload.get("document_type") or ""), CONFIRMED_DOCUMENT_TYPES
            ),
        }
        return self._insert(payload)


class ProjectLinksRepository(_BaseConfirmedRepository):
    table_name = "project_links"

    def list_for_project(self, project_id: str) -> list[dict[str, Any]]:
        return self._list_eq("project_id", project_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        payload = {
            **payload,
            "link_type": _check_enum(
                "link_type", str(payload.get("link_type") or ""), CONFIRMED_LINK_TYPES
            ),
        }
        return self._insert(payload)

    def update(self, link_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        return self._update_eq("id", link_id, updates)


class ProjectVersionsRepository(_BaseConfirmedRepository):
    table_name = "project_versions"

    def list_for_submission(self, submission_id: str) -> list[dict[str, Any]]:
        return self._list_eq("submission_id", submission_id, order_by="version_number")

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)


class EvaluatorsRepository(_BaseConfirmedRepository):
    table_name = "evaluators"

    def get_by_id(self, evaluator_id: str) -> dict[str, Any] | None:
        return self._get_one("id", evaluator_id)

    def get_by_profile_id(self, profile_id: str) -> dict[str, Any] | None:
        return self._get_one("profile_id", profile_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )


class EvaluatorAssignmentsRepository(_BaseConfirmedRepository):
    table_name = "evaluator_assignments"

    def get_by_id(self, assignment_id: str) -> dict[str, Any] | None:
        return self._get_one("id", assignment_id)

    def list_for_evaluator(self, evaluator_id: str) -> list[dict[str, Any]]:
        return self._list_eq("evaluator_id", evaluator_id, order_by="assigned_at")

    def list_for_project(self, project_id: str) -> list[dict[str, Any]]:
        return self._list_eq("project_id", project_id, order_by="assigned_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="assigned_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        clean_payload = dict(payload)
        if "assignment_status" in clean_payload:
            clean_payload["assignment_status"] = _check_enum(
                "assignment_status",
                str(clean_payload["assignment_status"]),
                CONFIRMED_ASSIGNMENT_STATUSES,
            )
        if "evaluation_level" in clean_payload:
            level_val = str(clean_payload["evaluation_level"])
            if level_val not in CONFIRMED_EVALUATION_LEVELS:
                raise ValueError(
                    f"Invalid evaluation_level '{level_val}'. "
                    f"Allowed values: {', '.join(CONFIRMED_EVALUATION_LEVELS)}."
                )
            clean_payload["evaluation_level"] = level_val
        return self._insert(clean_payload)

    def update(self, assignment_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        if "assignment_status" in updates:
            updates = {
                **updates,
                "assignment_status": _check_enum(
                    "assignment_status",
                    str(updates["assignment_status"]),
                    CONFIRMED_ASSIGNMENT_STATUSES,
                ),
            }
        return self._update_eq("id", assignment_id, updates)


class RubricVersionsRepository(_BaseConfirmedRepository):
    table_name = "rubric_versions"

    def get_by_id(self, rubric_version_id: str) -> dict[str, Any] | None:
        return self._get_one("id", rubric_version_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client,
            self.table_name,
            self._cols,
            order_by="version_number",
            page_size=page_size,
        )

    def get_active(self) -> dict[str, Any] | None:
        """Prefer latest `'approved'` rubric; otherwise fall back to latest `'proposed'`."""
        versions = self.list_all()
        approved = [v for v in versions if str(v.get("approval_status")) == "approved"]
        if approved:
            return max(approved, key=lambda v: int(v.get("version_number") or 0))
        proposed = [v for v in versions if str(v.get("approval_status")) == "proposed"]
        if proposed:
            return max(proposed, key=lambda v: int(v.get("version_number") or 0))
        return None


class EvaluationCriteriaRepository(_BaseConfirmedRepository):
    table_name = "evaluation_criteria"

    def list_for_rubric(self, rubric_version_id: str) -> list[dict[str, Any]]:
        rows = self._list_eq("rubric_version_id", rubric_version_id, order_by="display_order")
        return sorted(rows, key=lambda r: int(r.get("display_order") or 0))


class EvaluationsRepository(_BaseConfirmedRepository):
    table_name = "evaluations"

    def get_by_id(self, evaluation_id: str) -> dict[str, Any] | None:
        return self._get_one("id", evaluation_id)

    def get_by_assignment(self, assignment_id: str) -> dict[str, Any] | None:
        return self._get_one("assignment_id", assignment_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def list_by_assignment_ids(self, assignment_ids: set[str] | list[str]) -> list[dict[str, Any]]:
        wanted = {str(aid).strip() for aid in assignment_ids if str(aid).strip()}
        if not wanted:
            return []
        return [
            row
            for row in self.list_all()
            if str(row.get("assignment_id") or "").strip() in wanted
        ]

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        clean = self._clean(payload)
        if "evaluation_status" in clean:
            clean["evaluation_status"] = validate_evaluation_status(
                str(clean["evaluation_status"])
            )
        res = self.client.table(self.table_name).insert(clean).execute()
        return res.data[0] if res.data else None

    def update(self, evaluation_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        clean = self._clean(updates)
        if "evaluation_status" in clean:
            clean["evaluation_status"] = validate_evaluation_status(
                str(clean["evaluation_status"])
            )
        res = self.client.table(self.table_name).update(clean).eq("id", evaluation_id).execute()
        return res.data[0] if res.data else None


class EvaluationScoresRepository(_BaseConfirmedRepository):
    table_name = "evaluation_scores"

    def list_for_evaluation(self, evaluation_id: str) -> list[dict[str, Any]]:
        return self._list_eq("evaluation_id", evaluation_id)

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)

    def update(self, score_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        return self._update_eq("id", score_id, updates)


class EvaluationCommentsRepository(_BaseConfirmedRepository):
    table_name = "evaluation_comments"

    def list_for_evaluation(self, evaluation_id: str) -> list[dict[str, Any]]:
        return self._list_eq("evaluation_id", evaluation_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)


class EvaluationHistoryRepository(_BaseConfirmedRepository):
    table_name = "evaluation_history"

    def list_for_evaluation(self, evaluation_id: str) -> list[dict[str, Any]]:
        return self._list_eq("evaluation_id", evaluation_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)


class EvaluationCorrectionRequestsRepository(_BaseConfirmedRepository):
    table_name = "evaluation_correction_requests"

    def get_by_id(self, request_id: str) -> dict[str, Any] | None:
        return self._get_one("id", request_id)

    def list_for_evaluation(self, evaluation_id: str) -> list[dict[str, Any]]:
        return self._list_eq("evaluation_id", evaluation_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def get_pending_for_evaluation(self, evaluation_id: str) -> dict[str, Any] | None:
        for row in self.list_for_evaluation(evaluation_id):
            if str(row.get("status") or "").lower() == "pending":
                return row
        return None

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "status" in payload:
            payload = {
                **payload,
                "status": validate_correction_request_status(str(payload["status"])),
            }
        return self._insert(payload)

    def update(self, request_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        if "status" in updates:
            updates = {
                **updates,
                "status": validate_correction_request_status(str(updates["status"])),
            }
        return self._update_eq("id", request_id, updates)


class EvaluationCorrectionHistoryRepository(_BaseConfirmedRepository):
    table_name = "evaluation_correction_history"

    def list_for_evaluation(self, evaluation_id: str) -> list[dict[str, Any]]:
        return self._list_eq("evaluation_id", evaluation_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def list_for_request(self, correction_request_id: str) -> list[dict[str, Any]]:
        return self._list_eq("correction_request_id", correction_request_id, order_by="created_at")

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "action" in payload:
            payload = {
                **payload,
                "action": _check_enum(
                    "correction history action",
                    str(payload["action"]),
                    CONFIRMED_CORRECTION_HISTORY_ACTIONS,
                ),
            }
        return self._insert(payload)


class NotificationsRepository(_BaseConfirmedRepository):
    table_name = "notifications"

    def list_for_user(self, user_id: str) -> list[dict[str, Any]]:
        return self._list_eq("user_id", user_id, order_by="created_at")

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "notification_type" in payload:
            payload = {
                **payload,
                "notification_type": _check_enum(
                    "notification_type",
                    str(payload["notification_type"]),
                    CONFIRMED_NOTIFICATION_TYPES,
                ),
            }
        return self._insert(payload)


class AnnouncementsRepository(_BaseConfirmedRepository):
    table_name = "announcements"

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )


class RankingsRepository(_BaseConfirmedRepository):
    table_name = "rankings"

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client,
            self.table_name,
            self._cols,
            order_by="rank_position",
            page_size=page_size,
        )

    def list_for_hackathon(
        self,
        hackathon_id: str | None = None,
        *,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        filters = {"hackathon_id": hackathon_id} if hackathon_id else None
        return fetch_all_rows(
            self.client,
            self.table_name,
            self._cols,
            order_by="rank_position",
            page_size=page_size,
            filters=filters,
        )

    def get_by_id(self, ranking_id: str) -> dict[str, Any] | None:
        return self._get_one("id", ranking_id)

    def get_by_project(self, project_id: str) -> dict[str, Any] | None:
        return self._get_one("project_id", project_id)

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        return self._insert(payload)

    def update_computed_fields(
        self, ranking_id: str, computed: dict[str, Any]
    ) -> dict[str, Any] | None:
        """
        Update ONLY computed L1 ranking columns, preserving `id`, `created_at`,
        `final_rank`, `manual_adjustment_reason`, `submitted_to_admin`, and
        `submission_note` (mirroring migration 020's ON CONFLICT DO UPDATE).
        """
        allowed = {
            "evaluation_id",
            "rank_position",
            "total_score",
            "score_15_marks",
            "score_10_marks",
            "presentation_score",
            "updated_at",
        }
        unexpected = sorted(set(computed.keys()) - allowed)
        if unexpected:
            raise ValueError(
                f"update_computed_fields() cannot overwrite protected/non-computed column(s): {', '.join(unexpected)}."
            )
        return self._update_eq("id", ranking_id, computed)

    def apply_manual_adjustment(
        self,
        ranking_id: str,
        *,
        final_rank: int,
        reason: str,
        updated_at: str,
    ) -> dict[str, Any] | None:
        """
        Update ONLY manual adjustment columns (`final_rank`, `manual_adjustment_reason`,
        `updated_at`), preserving computed L1 scores, `rank_position`, and `evaluation_id`.
        Refuses to alter a row already submitted to Admin.
        """
        if final_rank < 1:
            raise ValueError("final_rank must be >= 1.")
        cleaned_reason = str(reason or "").strip()
        if not cleaned_reason:
            raise ValueError("manual_adjustment_reason is required.")
        existing = self.get_by_id(ranking_id)
        if not existing:
            return None
        if bool(existing.get("submitted_to_admin")):
            raise ValueError(
                f"Refusing to adjust ranking '{ranking_id}': already submitted to Admin."
            )
        return self._update_eq(
            "id",
            ranking_id,
            {
                "final_rank": int(final_rank),
                "manual_adjustment_reason": cleaned_reason,
                "updated_at": updated_at,
            },
        )

    def mark_submitted_to_admin(
        self,
        ranking_id: str,
        *,
        submission_note: str | None,
        updated_at: str,
    ) -> dict[str, Any] | None:
        """
        Mark a ranking row as submitted to Admin without overwriting computed
        scores, `rank_position`, `final_rank`, or `manual_adjustment_reason`.
        Refuses duplicate submission of an already-submitted row.
        """
        existing = self.get_by_id(ranking_id)
        if not existing:
            return None
        if bool(existing.get("submitted_to_admin")):
            raise ValueError(
                f"Ranking '{ranking_id}' has already been submitted to Admin."
            )
        return self._update_eq(
            "id",
            ranking_id,
            {
                "submitted_to_admin": True,
                "submission_note": submission_note,
                "updated_at": updated_at,
            },
        )

    def delete_unprotected_by_id(self, ranking_id: str) -> dict[str, Any] | None:
        """Delete a single stale ranking row ONLY if it has no manual adjustment or submission."""
        existing = self.get_by_id(ranking_id)
        if not existing:
            return None
        if is_protected_ranking_row(existing):
            raise ValueError(
                f"Refusing to delete protected ranking row '{ranking_id}'."
            )
        res = self.client.table(self.table_name).delete().eq("id", ranking_id).execute()
        return res.data[0] if res.data else None

    def replace_for_hackathon(self, hackathon_id: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Legacy destructive replace helper — refuses to wipe protected rows."""
        existing = self.list_for_hackathon(hackathon_id)
        protected = [r for r in existing if is_protected_ranking_row(r)]
        if protected:
            raise ValueError(
                f"Refusing to replace rankings for hackathon '{hackathon_id}': "
                f"{len(protected)} protected row(s) exist."
            )
        self.client.table(self.table_name).delete().eq("hackathon_id", hackathon_id).execute()
        if not rows:
            return []
        cleaned = [self._clean(row) for row in rows]
        res = self.client.table(self.table_name).insert(cleaned).execute()
        return res.data or []


class RankingAuditHistoryRepository(_BaseConfirmedRepository):
    table_name = "ranking_audit_history"

    def list_for_project(self, project_id: str) -> list[dict[str, Any]]:
        return self._list_eq("project_id", project_id, order_by="created_at")

    def list_for_ranking(self, ranking_id: str) -> list[dict[str, Any]]:
        return self._list_eq("ranking_id", ranking_id, order_by="created_at")

    def list_all(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        return fetch_all_rows(
            self.client, self.table_name, self._cols, order_by="created_at", page_size=page_size
        )

    def create(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if "action" in payload:
            payload = {
                **payload,
                "action": _check_enum(
                    "ranking audit action",
                    str(payload["action"]),
                    CONFIRMED_RANKING_AUDIT_ACTIONS,
                ),
            }
        return self._insert(payload)


class TeammateDatabase:
    """Facade exposing confirmed repositories for all 29 tables (001–018 + 019 + 024)."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.domains = DomainsRepository(client)
        self.profiles = ProfilesRepository(client)
        self.user_roles = UserRolesRepository(client)
        self.participant_usernames = ParticipantUsernamesRepository(client)
        self.participants = ParticipantsRepository(client)
        self.participant_registrations = ParticipantRegistrationsRepository(client)
        self.teams = TeamsRepository(client)
        self.team_members = TeamMembersRepository(client)
        self.team_invitations = TeamInvitationsRepository(client)
        self.hackathons = HackathonsRepository(client)
        self.projects = ProjectsRepository(client)
        self.project_submissions = ProjectSubmissionsRepository(client)
        self.project_documents = ProjectDocumentsRepository(client)
        self.project_links = ProjectLinksRepository(client)
        self.project_versions = ProjectVersionsRepository(client)
        self.evaluators = EvaluatorsRepository(client)
        self.evaluator_assignments = EvaluatorAssignmentsRepository(client)
        self.rubric_versions = RubricVersionsRepository(client)
        self.evaluation_criteria = EvaluationCriteriaRepository(client)
        self.evaluations = EvaluationsRepository(client)
        self.evaluation_scores = EvaluationScoresRepository(client)
        self.evaluation_comments = EvaluationCommentsRepository(client)
        self.evaluation_history = EvaluationHistoryRepository(client)
        self.evaluation_correction_requests = EvaluationCorrectionRequestsRepository(client)
        self.evaluation_correction_history = EvaluationCorrectionHistoryRepository(client)
        self.notifications = NotificationsRepository(client)
        self.announcements = AnnouncementsRepository(client)
        self.rankings = RankingsRepository(client)
        self.ranking_audit_history = RankingAuditHistoryRepository(client)

    def get_confirmed_overview(self, *, page_size: int = 500) -> dict[str, Any]:
        """Read-only summary using `.range()` pagination across the 26 confirmed tables."""
        profiles = self.profiles.list_all(page_size=page_size)
        user_roles = fetch_all_rows(
            self.client,
            "user_roles",
            _select_clause("user_roles"),
            order_by="created_at",
            page_size=page_size,
        )
        teams = self.teams.list_all(page_size=page_size)
        team_members = self.team_members.list_all(page_size=page_size)
        projects = self.projects.list_all(page_size=page_size)
        evaluations = self.evaluations.list_all(page_size=page_size)
        rankings = self.rankings.list_all(page_size=page_size)

        role_counts: dict[str, int] = {}
        for row in user_roles:
            role_name = str(row.get("role") or "").strip().lower() or "unknown"
            role_counts[role_name] = role_counts.get(role_name, 0) + 1

        member_counts_by_team: dict[str, int] = {}
        for row in team_members:
            tid = str(row.get("team_id") or "").strip()
            if tid:
                member_counts_by_team[tid] = member_counts_by_team.get(tid, 0) + 1

        teams_exceeding_limit = [
            {
                "teamId": str(team.get("id") or ""),
                "teamName": str(team.get("team_name") or ""),
                "memberCount": member_counts_by_team.get(str(team.get("id") or ""), 0),
                "maxAllowed": MAX_TEAM_SIZE,
            }
            for team in teams
            if member_counts_by_team.get(str(team.get("id") or ""), 0) > MAX_TEAM_SIZE
        ]

        eval_status_counts: dict[str, int] = {}
        for row in evaluations:
            ev_status = str(row.get("evaluation_status") or "").strip().lower() or "unknown"
            eval_status_counts[ev_status] = eval_status_counts.get(ev_status, 0) + 1

        return {
            "schemaStatus": "confirmed_all_26_tables",
            "migration019Included": True,
            "maxTeamSize": MAX_TEAM_SIZE,
            "confirmedEnums": {
                "evaluationStatuses": list(CONFIRMED_EVALUATION_STATUSES),
                "correctionRequestStatuses": list(CONFIRMED_CORRECTION_REQUEST_STATUSES),
                "evaluationLevels": list(CONFIRMED_EVALUATION_LEVELS),
                "teamMemberRoles": list(CONFIRMED_TEAM_MEMBER_ROLES),
                "invitationStatuses": list(CONFIRMED_INVITATION_STATUSES),
                "signupTrigger": CONFIRMED_SIGNUP_TRIGGER_BEHAVIOR,
            },
            "counts": {
                "profiles": len(profiles),
                "userRoles": len(user_roles),
                "teams": len(teams),
                "teamMembers": len(team_members),
                "projects": len(projects),
                "evaluations": len(evaluations),
                "rankings": len(rankings),
            },
            "rolesBreakdown": role_counts,
            "evaluationStatusBreakdown": eval_status_counts,
            "teamsExceedingMaxSize": teams_exceeding_limit,
            "unconfirmedTables": list(UNCONFIRMED_TABLES),
            "schemaGapsVsLegacy": SCHEMA_GAPS_VS_LEGACY,
        }

    def list_teams_with_member_counts(self, *, page_size: int = 500) -> list[dict[str, Any]]:
        """Return confirmed teams joined in memory with member counts and projects."""
        teams = self.teams.list_all(page_size=page_size)
        members = self.team_members.list_all(page_size=page_size)
        projects = self.projects.list_all(page_size=page_size)

        members_by_team: dict[str, list[dict[str, Any]]] = {}
        for row in members:
            tid = str(row.get("team_id") or "").strip()
            if tid:
                members_by_team.setdefault(tid, []).append(row)

        projects_by_team: dict[str, dict[str, Any]] = {}
        for proj in projects:
            tid = str(proj.get("team_id") or "").strip()
            if tid:
                projects_by_team[tid] = proj

        items: list[dict[str, Any]] = []
        for team in teams:
            tid = str(team.get("id") or "").strip()
            team_members = members_by_team.get(tid, [])
            proj = projects_by_team.get(tid)
            count = len(team_members)
            items.append(
                {
                    "teamId": tid,
                    "teamName": str(team.get("team_name") or ""),
                    "collegeName": str(team.get("college_name") or ""),
                    "department": str(team.get("department") or ""),
                    "memberCount": count,
                    "maxTeamSize": MAX_TEAM_SIZE,
                    "exceedsMaxTeamSize": count > MAX_TEAM_SIZE,
                    "members": [
                        {
                            "participantId": str(m.get("participant_id") or ""),
                            "memberRole": str(m.get("member_role") or ""),
                            "joinedAt": m.get("joined_at"),
                        }
                        for m in team_members
                    ],
                    "project": (
                        {
                            "id": str(proj.get("id") or ""),
                            "hackathonId": str(proj.get("hackathon_id") or ""),
                            "projectTitle": str(proj.get("project_title") or ""),
                            "description": str(proj.get("description") or ""),
                            "problemStatement": str(proj.get("problem_statement") or ""),
                            "solution": str(proj.get("solution") or ""),
                            "techStack": proj.get("tech_stack") or [],
                            "aiTools": proj.get("ai_tools") or [],
                            "createdAt": proj.get("created_at"),
                            "updatedAt": proj.get("updated_at"),
                        }
                        if proj
                        else None
                    ),
                    "createdAt": team.get("created_at"),
                    "updatedAt": team.get("updated_at"),
                }
            )
        return items

    def list_rankings_with_projects(
        self,
        *,
        hackathon_id: str | None = None,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        """Join confirmed rankings with projects, teams, and evaluations in memory."""
        rankings = (
            self.rankings.list_for_hackathon(hackathon_id, page_size=page_size)
            if hackathon_id
            else self.rankings.list_all(page_size=page_size)
        )
        projects = self.projects.list_all(hackathon_id=hackathon_id, page_size=page_size)
        teams = self.teams.list_all(page_size=page_size)
        evaluations = self.evaluations.list_all(page_size=page_size)

        projects_by_id = {str(p.get("id") or ""): p for p in projects}
        teams_by_id = {str(t.get("id") or ""): t for t in teams}
        evals_by_id = {str(e.get("id") or ""): e for e in evaluations}

        results: list[dict[str, Any]] = []
        for rank in rankings:
            pid = str(rank.get("project_id") or "")
            eid = str(rank.get("evaluation_id") or "")
            proj = projects_by_id.get(pid)
            tid = str((proj or {}).get("team_id") or "")
            team = teams_by_id.get(tid)
            ev = evals_by_id.get(eid)
            results.append(
                {
                    "rankingId": str(rank.get("id") or ""),
                    "hackathonId": str(rank.get("hackathon_id") or ""),
                    "rankPosition": rank.get("rank_position"),
                    "finalRank": rank.get("final_rank"),
                    "manualAdjustmentReason": rank.get("manual_adjustment_reason"),
                    "submittedToAdmin": bool(rank.get("submitted_to_admin")),
                    "submissionNote": rank.get("submission_note"),
                    "totalScore": (
                        float(rank["total_score"]) if rank.get("total_score") is not None else None
                    ),
                    "score15Marks": (
                        float(rank["score_15_marks"])
                        if rank.get("score_15_marks") is not None
                        else None
                    ),
                    "score10Marks": (
                        float(rank["score_10_marks"])
                        if rank.get("score_10_marks") is not None
                        else None
                    ),
                    "presentationScore": (
                        float(rank["presentation_score"])
                        if rank.get("presentation_score") is not None
                        else None
                    ),
                    "projectId": pid,
                    "projectTitle": str((proj or {}).get("project_title") or ""),
                    "teamId": tid,
                    "teamName": str((team or {}).get("team_name") or ""),
                    "evaluationId": eid,
                    "evaluationStatus": (ev or {}).get("evaluation_status"),
                    "finalizedAt": (ev or {}).get("finalized_at"),
                    "createdAt": rank.get("created_at"),
                    "updatedAt": rank.get("updated_at"),
                }
            )
        return results
