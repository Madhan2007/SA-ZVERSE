"""
Role-scoped adapters for the teammate's 26-table Supabase PostgreSQL schema
(`avjezfukuimxmjibcwaw` — NOT connected yet).

Uses ONLY verified columns/enums from migrations `001`–`018` in `SA_ZVERSE_SUPABASE.zip`.
Enforces fail-closed role, ownership, assignment, evaluation-lock, and max-team-size (2)
checks in Python (compensating for `SUPABASE_SERVICE_ROLE_KEY` bypassing RLS).
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
import uuid
import weakref
from collections.abc import Collection
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from fastapi import HTTPException, status

from app.core.config import Settings
from app.core.authorization import (
    assert_can_modify_evaluation,
    assert_evaluator_assigned_to_project,
    assert_participant_owns_team,
    assert_role,
    fail_closed_assignments_unconfigured,
    filter_teams_for_user,
    is_admin,
)
from app.core.supabase_auth import BLOCKED_ACCOUNT_STATUSES
from app.repositories.teammate_schema import (
    ALLOWED_ADMIN_REGISTRATION_STATUSES,
    CONFIRMED_CORRECTION_REQUEST_STATUSES,
    CONFIRMED_EVALUATION_LEVELS,
    CONFIRMED_EVALUATION_STATUSES,
    CONFIRMED_SIGNUP_TRIGGER_BEHAVIOR,
    TeammateDatabase,
    map_db_level_to_ui,
    validate_correction_request_status,
    validate_evaluation_status,
)
from app.services.team_names import NAME_TAKEN, name_conflict, named_team, require_available_name
from app.services.submission_files import check_project_files, uses_hosted_storage
from app.services.drive_service import STORED_DOCUMENT_ID, build_drive_preview_url, extract_google_drive_file_id
from app.services.evaluation_logic import (
    EVENT_NAME,
    EVENT_SUBTITLE,
    TIE_BREAK_RULES,
    utc_now_iso,
)
from app.services.team_membership import (
    MAX_TEAM_SIZE,
    TEAM_FULL_ERROR_MESSAGE,
    TeamSizeLimitError,
    invitation_mutation_lock,
    leader_registration_lock,
    team_mutation_lock,
)

logger = logging.getLogger(__name__)

# Exact deterministic tie-break rules executed in PostgreSQL by Migration 023
# (`public.generate_l1_rankings`). Legacy Python `TIE_BREAK_RULES` in
# `evaluation_logic.py` remains untouched for `AUTH_MODE=legacy`.
SUPABASE_TIE_BREAK_RULES: list[str] = [
    "Higher total Level 1 score",
    "Higher marks in Tool Integration and Action",
    "Higher marks in Reasoning and Decision-Making",
    "Earlier project submission timestamp",
    "Alphabetical order of Team ID (fallback: Project ID)",
]

# Short read-only TTL cache (5 minutes) strictly for immutable/rarely changing
# lookup data (`domains` and `active_rubric`). Keyed via WeakKeyDictionary on
# `db.client` so garbage-collected test clients can never collide on reused IDs.
_LOOKUP_CACHE_TTL_SECONDS = 300.0
_LOOKUP_CACHE_LOCK = threading.Lock()
_DOMAIN_NAME_CACHE: weakref.WeakKeyDictionary[Any, dict[str, tuple[float, str]]] = (
    weakref.WeakKeyDictionary()
)
_DOMAINS_LIST_CACHE: weakref.WeakKeyDictionary[
    Any, dict[int, tuple[float, list[dict[str, Any]]]]
] = weakref.WeakKeyDictionary()
_RUBRIC_CACHE: weakref.WeakKeyDictionary[Any, tuple[float, dict[str, Any]]] = (
    weakref.WeakKeyDictionary()
)


def invalidate_lookup_caches() -> None:
    """Clear in-memory read-only lookup caches for domains and active rubric."""
    with _LOOKUP_CACHE_LOCK:
        _DOMAIN_NAME_CACHE.clear()
        _DOMAINS_LIST_CACHE.clear()
        _RUBRIC_CACHE.clear()


def _get_cached_domains_list(db: TeammateDatabase, page_size: int = 500) -> list[dict[str, Any]]:
    now = time.monotonic()
    with _LOOKUP_CACHE_LOCK:
        try:
            client_lists = _DOMAINS_LIST_CACHE.get(db.client)
            entry = client_lists.get(page_size) if client_lists else None
            if entry and entry[0] > now:
                return entry[1]
        except TypeError:
            pass
    rows = db.domains.list_all(page_size=page_size)
    with _LOOKUP_CACHE_LOCK:
        try:
            _DOMAINS_LIST_CACHE.setdefault(db.client, {})[page_size] = (
                now + _LOOKUP_CACHE_TTL_SECONDS,
                rows,
            )
            name_bucket = _DOMAIN_NAME_CACHE.setdefault(db.client, {})
            for d in rows:
                did = str(d.get("id") or "")
                if did:
                    name_bucket[did] = (
                        now + _LOOKUP_CACHE_TTL_SECONDS,
                        str(d.get("name") or ""),
                    )
        except TypeError:
            pass
    return rows


def _get_cached_domain_name(db: TeammateDatabase, domain_id: str) -> str:
    if not domain_id:
        return ""
    now = time.monotonic()
    with _LOOKUP_CACHE_LOCK:
        try:
            bucket = _DOMAIN_NAME_CACHE.get(db.client)
            entry = bucket.get(domain_id) if bucket else None
            if entry and entry[0] > now:
                return entry[1]
        except TypeError:
            pass
    domain_row = db.domains.get_by_id(domain_id)
    domain_name = str((domain_row or {}).get("name") or "")
    with _LOOKUP_CACHE_LOCK:
        try:
            _DOMAIN_NAME_CACHE.setdefault(db.client, {})[domain_id] = (
                now + _LOOKUP_CACHE_TTL_SECONDS,
                domain_name,
            )
        except TypeError:
            pass
    return domain_name

# Map legacy frontend rubric keys to normalized criterion name patterns (from migration 008).
_CRITERION_KEY_ALIASES: dict[str, str] = {
    "problem_relevance": "problem relevance",
    "agent_architecture": "agent architecture and design",
    "tool_integration": "tool integration",
    "testing_reliability": "testing, reliability",
    "innovation": "innovation and originality",
    "reasoning_decision": "reasoning and decision-making",
    "working_prototype": "working prototype and demo",
    "presentation": "presentation",
}


def _slug_criterion_name(name: str) -> str:
    low = str(name or "").strip().lower()
    for key, prefix in _CRITERION_KEY_ALIASES.items():
        if low.startswith(prefix):
            return key
    return re.sub(r"[^a-z0-9]+", "_", low).strip("_")


def _submission_or_assets_match_file(
    file_id: str,
    *,
    submission: dict[str, Any] | None,
    documents: list[dict[str, Any]],
    links: list[dict[str, Any]],
) -> bool:
    if STORED_DOCUMENT_ID.fullmatch(file_id):
        return any(
            doc.get("document_url") == f"/api/participant/files/{file_id}"
            and doc.get("document_type") in {"report", "abstract", "ppt"}
            for doc in documents
        )
    if submission:
        if str(submission.get("video_file_id") or "") == file_id:
            return True
        video_url = str(submission.get("video_url") or "")
        if file_id == _extract_file_id_from_url(video_url):
            return True
    for doc in documents:
        if file_id in str(doc.get("document_url") or ""):
            return True
    for link in links:
        if file_id == _extract_file_id_from_url(str(link.get("link_url") or "")):
            return True
    return False


_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"}
_LOCAL_FILE_URL_PATTERN = re.compile(r"/files/(local-[a-zA-Z0-9]+)")


def _extract_file_id_from_url(url: str) -> str:
    cleaned = str(url or "").strip()
    if not cleaned:
        return ""
    stored_key = cleaned.removeprefix("/api/participant/files/")
    if stored_key != cleaned and STORED_DOCUMENT_ID.fullmatch(stored_key):
        return stored_key
    local_match = _LOCAL_FILE_URL_PATTERN.search(cleaned)
    if local_match:
        return local_match.group(1)
    if "drive.google.com" in cleaned.lower():
        try:
            return extract_google_drive_file_id(cleaned)
        except ValueError:
            return ""
    return ""


def _filename_from_url(url: str) -> str:
    cleaned = str(url or "").strip()
    if not cleaned:
        return "Attachment"
    path = urlparse(cleaned).path
    name = PurePosixPath(path).name
    return name or "Attachment"


def _serialize_project_document_entry(
    doc: dict[str, Any],
    *,
    file_route_prefix: str,
) -> dict[str, Any]:
    doc_url = str(doc.get("document_url") or "")
    file_id = _extract_file_id_from_url(doc_url)
    is_local = file_id.startswith("local-") or file_id.startswith("sb-")
    preview_url = (
        build_drive_preview_url(file_id) if file_id and not is_local else ""
    )
    authorized_endpoint = f"{file_route_prefix}/{file_id}" if file_id else ""
    raw_name = _filename_from_url(doc_url)
    if (raw_name.startswith("sb-") or raw_name.startswith("local-")) and "_" in raw_name:
        raw_name = raw_name.split("_", 1)[-1]
    return {
        "id": str(doc["id"]),
        "fileId": file_id,
        "type": doc.get("document_type"),
        "name": raw_name,
        "url": doc_url,
        "previewUrl": preview_url,
        "authorizedEndpoint": authorized_endpoint,
    }


def _is_image_document(doc: dict[str, Any]) -> bool:
    doc_url = str(doc.get("document_url") or "")
    suffix = Path(urlparse(doc_url).path).suffix.lower()
    return suffix in _IMAGE_EXTENSIONS


def _parse_utc_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _build_legacy_compat_project_dict(
    project: dict[str, Any],
    *,
    submission: dict[str, Any] | None,
    documents: list[dict[str, Any]],
    links: list[dict[str, Any]],
    file_route_prefix: str,
    domain_name: str = "",
) -> dict[str, Any]:
    sub = submission or {}
    video_file_id = str(sub.get("video_file_id") or "")
    video_url = sub.get("video_url")
    if not video_file_id and video_url:
        video_file_id = _extract_file_id_from_url(str(video_url))

    is_local_video = video_file_id.startswith("local-")
    source_video_url = str(sub.get("source_video_url") or "")
    copied_file_id = str(sub.get("copied_file_id") or "")
    copied_file_url = str(sub.get("copied_file_url") or "")
    raw_copy_status = str(sub.get("copy_status") or "none").strip().lower()
    copied_to_organizer = (raw_copy_status == "copied") or bool(copied_file_id or copied_file_url)
    effective_copy_status = "copied" if copied_to_organizer else raw_copy_status
    fallback_source_url = source_video_url or str(video_url or "")
    effective_demo_video_url = (
        copied_file_url
        if (copied_to_organizer and copied_file_url)
        else fallback_source_url
    )
    effective_drive_file_id = (
        copied_file_id
        if (copied_to_organizer and copied_file_id)
        else video_file_id
    )
    has_video = bool(
        effective_demo_video_url or video_url or video_file_id or copied_file_id
    )
    access_verified: bool | None = bool(copied_to_organizer) if has_video else None
    demo_video_status = (
        "Copied"
        if copied_to_organizer
        else "Submitted"
        if has_video
        else "Not Submitted"
    )

    drive_folder_url = str(sub.get("drive_folder_url") or "")
    drive_folder_id = str(sub.get("drive_folder_id") or "")
    drive_folder = (
        {
            "folderId": drive_folder_id,
            "folderUrl": drive_folder_url,
            "folderName": str(sub.get("drive_folder_name") or ""),
            "checklist": sub.get("drive_folder_checklist"),
            "verifiedAt": sub.get("drive_folder_verified_at"),
        }
        if (drive_folder_id or drive_folder_url)
        else None
    )
    organizer_video_copy = (
        {
            "sourceVideoUrl": source_video_url,
            "copiedFileId": copied_file_id,
            "copiedFileUrl": copied_file_url,
            "copiedFileName": str(sub.get("copied_file_name") or ""),
            "copiedAt": sub.get("copied_at"),
            "copyStatus": effective_copy_status,
        }
        if (copied_to_organizer or source_video_url or raw_copy_status in {"submitted", "failed"})
        else None
    )

    github_url = next(
        (str(link.get("link_url") or "") for link in links if link.get("link_type") == "github"),
        "",
    )
    website_url = next(
        (str(link.get("link_url") or "") for link in links if link.get("link_type") == "website"),
        "",
    )
    demo_video = None
    if has_video:
        demo_video = {
            "url": effective_demo_video_url,
            "driveFileId": effective_drive_file_id,
            "sourceVideoUrl": source_video_url,
            "copiedFileId": copied_file_id,
            "copiedFileUrl": copied_file_url,
            "copiedToOrganizer": copied_to_organizer,
            "previewUrl": (
                build_drive_preview_url(effective_drive_file_id)
                if effective_drive_file_id and not is_local_video
                else ""
            ),
            "authorizedEndpoint": (
                f"{file_route_prefix}/{effective_drive_file_id}"
                if effective_drive_file_id
                else ""
            ),
            "accessVerified": access_verified,
            "copyStatus": effective_copy_status,
        }

    documentation_items: list[dict[str, Any]] = []
    architecture_items: list[dict[str, Any]] = []
    supporting_items: list[dict[str, Any]] = []
    for doc in documents:
        serialized = _serialize_project_document_entry(doc, file_route_prefix=file_route_prefix)
        doc_type = str(doc.get("document_type") or "").strip().lower()
        if doc_type in {"report", "abstract"}:
            documentation_items.append(serialized)
        elif doc_type == "ppt":
            supporting_items.append(serialized)
        elif doc_type == "other" and _is_image_document(doc):
            architecture_items.append(serialized)
        else:
            supporting_items.append(serialized)

    domain_id = str(project.get("domain_id") or "")
    return {
        "id": str(project["id"]),
        "teamId": str(project["team_id"]),
        "hackathonId": str(project["hackathon_id"]),
        "domainId": domain_id,
        "domain": domain_name or domain_id,
        "projectTitle": str(project.get("project_title") or ""),
        "title": str(project.get("project_title") or ""),
        "description": str(project.get("description") or ""),
        "problemStatement": str(project.get("problem_statement") or ""),
        "objectives": str(project.get("objectives") or ""),
        "solution": str(project.get("solution") or ""),
        "techStack": project.get("tech_stack") or [],
        "modelsAndTools": project.get("ai_tools") or [],
        "aiTools": project.get("ai_tools") or [],
        "technologies": ", ".join(project.get("tech_stack") or []),
        "githubUrl": github_url,
        "websiteUrl": website_url,
        "submissionStatus": str(sub.get("submission_status") or "draft"),
        "demo_video_url": video_url,
        "demoVideoUrl": effective_demo_video_url,
        "sourceVideoUrl": source_video_url,
        "copiedFileUrl": copied_file_url,
        "copiedVideoUrl": copied_file_url if (copied_to_organizer and copied_file_url) else None,
        "copiedToOrganizer": copied_to_organizer,
        "copyStatus": effective_copy_status,
        "demoVideoStatus": demo_video_status,
        "demoVideoAccessVerified": access_verified,
        "organizerVideoCopy": organizer_video_copy,
        "drive_file_id": effective_drive_file_id or None,
        "driveFileId": effective_drive_file_id,
        "driveFolderUrl": drive_folder_url,
        "driveFolderId": drive_folder_id,
        "driveFolder": drive_folder,
        "demoVideo": demo_video,
        "documentation": documentation_items,
        "links": [
            {"id": str(l["id"]), "type": l.get("link_type"), "url": l.get("link_url")}
            for l in links
        ],
        "architectureImage": architecture_items,
        "supportingFiles": supporting_items,
    }


def _find_project_evaluation_and_lock(
    db: TeammateDatabase,
    project_id: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, bool, str]:
    """Return (assignment, evaluation, is_locked, lock_reason) for a project's L1 eval."""
    assignments = db.evaluator_assignments.list_for_project(project_id)
    l1_assignment = next(
        (a for a in assignments if str(a.get("evaluation_level") or "") == "L1"),
        assignments[0] if assignments else None,
    )
    if not l1_assignment:
        return None, None, False, ""

    evaluation = db.evaluations.get_by_assignment(str(l1_assignment["id"]))
    if not evaluation:
        return l1_assignment, None, False, ""

    ev_status = str(evaluation.get("evaluation_status") or "").lower()
    pending_corr = db.evaluation_correction_requests.get_pending_for_evaluation(
        str(evaluation["id"])
    )
    if ev_status == "finalized":
        return (
            l1_assignment,
            evaluation,
            True,
            "Evaluation is finalized. Demo video submission is locked and cannot be modified.",
        )
    if pending_corr:
        return (
            l1_assignment,
            evaluation,
            True,
            "Evaluation is locked pending admin approval for a correction request.",
        )
    return l1_assignment, evaluation, False, ""


def _is_uuid_value(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _classify_document_type(entry: dict[str, Any], *, default_type: str) -> str:
    name = str(entry.get("name") or entry.get("fileName") or entry.get("url") or "").lower()
    mime = str(entry.get("mimeType") or "").lower()
    if default_type == "report":
        return "report"
    if name.endswith((".ppt", ".pptx")) or "presentation" in mime or "powerpoint" in mime:
        return "ppt"
    return default_type


def _safe_registration_http_error(exc: Exception, *, default_detail: str) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, TeamSizeLimitError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if name_conflict(exc):
        return HTTPException(409, NAME_TAKEN)
    raw = str(exc).lower()
    if "team is full" in raw or "maximum 2 participants" in raw:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=TEAM_FULL_ERROR_MESSAGE
        )
    if "23505" in raw or "duplicate key" in raw or "unique constraint" in raw:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A conflicting registration or team membership record already exists.",
        )
    if "23503" in raw or "foreign key" in raw:
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Referenced domain, hackathon, or participant record is invalid.",
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=default_detail,
    )


class ParticipantSupabaseAdapter:
    """Participant adapter using confirmed columns from migrations 001–019."""

    def __init__(self, db: TeammateDatabase) -> None:
        self.db = db

    def list_active_domains(self) -> dict[str, list[dict[str, Any]]]:
        """Return active domains from `public.domains` matching the frontend contract."""
        try:
            rows = self.db.domains.list_all(active_only=True)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Project domains could not be loaded right now.",
            ) from exc

        return {
            "domains": [
                {
                    "id": str(row["id"]),
                    "value": str(row["id"]),
                    "label": str(row.get("name") or ""),
                    "name": str(row.get("name") or ""),
                    "description": str(row.get("description") or ""),
                }
                for row in rows
                if row.get("is_active") is not False
            ]
        }

    def resolve_active_domain(self, domain_value: str) -> dict[str, Any]:
        """Validate `domain_value` (UUID or exact name) strictly against active `public.domains`."""
        cleaned = str(domain_value or "").strip()
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Project domain is required.",
            )
        try:
            active_domains = [
                row
                for row in self.db.domains.list_all(active_only=True)
                if row.get("is_active") is not False
            ]
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Project domains could not be verified right now.",
            ) from exc

        if _is_uuid_value(cleaned):
            matched = next((row for row in active_domains if str(row.get("id")) == cleaned), None)
            if matched:
                return matched

        lowered = cleaned.lower()
        matched_by_name = next(
            (row for row in active_domains if str(row.get("name") or "").strip().lower() == lowered),
            None,
        )
        if matched_by_name:
            return matched_by_name

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Selected domain '{cleaned}' is not valid or is inactive.",
        )

    def _assert_hackathon_registration_open(
        self,
        row: dict[str, Any],
        *,
        now: datetime | None = None,
    ) -> None:
        current_status = str(row.get("status") or "").strip().lower()
        if current_status != "registration_open":
            detail = (
                "Hackathon registration has closed."
                if current_status == "registration_closed"
                else "Hackathon registration is not currently open."
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            )

        current_time = now or datetime.now(timezone.utc)
        try:
            start_dt = _parse_utc_timestamp(row.get("registration_start"))
            end_dt = _parse_utc_timestamp(row.get("registration_end"))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hackathon registration window timestamps are invalid.",
            ) from exc

        if start_dt and current_time < start_dt:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hackathon registration has not opened yet.",
            )
        if end_dt and current_time > end_dt:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hackathon registration has closed.",
            )

    def _resolve_hackathon_for_registration(self) -> dict[str, Any]:
        try:
            hackathons = self.db.hackathons.list_all()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Hackathon configuration could not be loaded right now.",
            ) from exc

        if not hackathons:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="No hackathon is configured for registration.",
            )

        open_rows = [
            h
            for h in hackathons
            if str(h.get("status") or "").strip().lower() == "registration_open"
        ]
        if not open_rows:
            statuses = {str(h.get("status") or "").strip().lower() for h in hackathons}
            detail = (
                "Hackathon registration has closed."
                if statuses == {"registration_closed"}
                else "Hackathon registration is not currently open."
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            )

        now = datetime.now(timezone.utc)
        not_started = False
        already_ended = False
        for row in open_rows:
            try:
                self._assert_hackathon_registration_open(row, now=now)
                return row
            except HTTPException as exc:
                msg = str(exc.detail or "").lower()
                if "not opened yet" in msg:
                    not_started = True
                elif "has closed" in msg:
                    already_ended = True
                else:
                    logger.warning(
                        "Ignoring hackathon %s with invalid registration window timestamps.",
                        row.get("id"),
                    )

        if not_started and not already_ended:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hackathon registration has not opened yet.",
            )
        if already_ended and not not_started:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hackathon registration has closed.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hackathon registration is not currently open.",
        )

    def _require_registration_open_for_team(
        self,
        team_id: str,
        *,
        project: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        target_project = project if project is not None else self.db.projects.get_by_team(team_id)
        hackathon_id = str((target_project or {}).get("hackathon_id") or "").strip()
        if hackathon_id:
            hackathon = self.db.hackathons.get_by_id(hackathon_id)
            if not hackathon:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Hackathon configuration for this team could not be verified.",
                )
            self._assert_hackathon_registration_open(hackathon)
            return hackathon
        return self._resolve_hackathon_for_registration()

    def _find_auth_user_by_email(self, email: str) -> dict[str, Any] | None:
        target = str(email or "").strip().lower()
        if not target:
            return None
        auth_client = getattr(self.db.client, "auth", None)
        admin_api = getattr(auth_client, "admin", None)
        if admin_api is None or not callable(getattr(admin_api, "list_users", None)):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Team member identity verification is unavailable right now.",
            )
        page = 1
        per_page = 100
        while True:
            try:
                batch = admin_api.list_users(page=page, per_page=per_page)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Unable to verify team member account identity right now.",
                ) from exc
            users = batch if isinstance(batch, list) else []
            for user in users:
                user_email = (
                    user.get("email") if isinstance(user, dict) else getattr(user, "email", None)
                )
                user_id = (
                    user.get("id") if isinstance(user, dict) else getattr(user, "id", None)
                )
                email_confirmed_at = (
                    user.get("email_confirmed_at")
                    if isinstance(user, dict)
                    else getattr(user, "email_confirmed_at", None)
                )
                if str(user_email or "").strip().lower() == target and user_id:
                    return {
                        "id": str(user_id),
                        "email": str(user_email).strip().lower(),
                        "email_confirmed_at": email_confirmed_at,
                    }
            if len(users) < per_page:
                break
            page += 1
        return None

    def _validate_member_identity_for_team(
        self,
        email: str,
        *,
        leader_profile_id: str | None = None,
        target_team_id: str | None = None,
    ) -> tuple[str, dict[str, Any] | None]:
        """
        Resolve and authorize a candidate team member strictly from Supabase Auth,
        `public.profiles`, `public.user_roles`, and `public.team_members`.
        Returns `(member_profile_id, existing_participant_row_or_none)`.
        """
        cleaned_email = str(email or "").strip().lower()
        auth_user = self._find_auth_user_by_email(cleaned_email)
        if not auth_user:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Team member '{cleaned_email}' must sign up for a SA-ZVERSE-AI "
                    "participant account before being added to a team."
                ),
            )
        if not auth_user.get("email_confirmed_at"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Team member must verify their email address before being added to a team.",
            )
        member_profile_id = auth_user["id"]
        if leader_profile_id and member_profile_id == leader_profile_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This participant is already a member of the team.",
            )

        profile = self.db.profiles.get_by_id(member_profile_id)
        if not profile:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Team member account profile could not be verified.",
            )
        acct_status = str(profile.get("account_status") or "").strip().lower()
        if acct_status in BLOCKED_ACCOUNT_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="The invited team member account is inactive or suspended.",
            )

        roles = self.db.user_roles.get_roles_for_user(member_profile_id)
        if "participant" not in roles:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Only active participant accounts can be added as team members.",
            )

        existing_participant = self.db.participants.get_by_profile_id(member_profile_id)
        if existing_participant:
            memberships = self.db.team_members.list_for_participant(str(existing_participant["id"]))
            if memberships:
                if target_team_id and any(
                    str(m.get("team_id") or "") == target_team_id for m in memberships
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This participant is already a member of the team.",
                    )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This participant already belongs to another team.",
                )
        return member_profile_id, existing_participant

    def _rollback_registration_rows(
        self,
        *,
        assignment_ids: list[str] | None = None,
        link_ids: list[str],
        document_ids: list[str],
        submission_id: str | None,
        project_id: str | None,
        team_id: str | None,
        registration_ids: list[str],
        participant_ids: list[str],
        restore_leader_phone: tuple[str, Any] | None = None,
    ) -> None:
        cleanup_steps: list[tuple[str, str, str]] = []
        for aid in assignment_ids or []:
            cleanup_steps.append(("evaluator_assignments", "id", aid))
        for lid in link_ids:
            cleanup_steps.append(("project_links", "id", lid))
        for did in document_ids:
            cleanup_steps.append(("project_documents", "id", did))
        if submission_id:
            cleanup_steps.append(("project_submissions", "id", submission_id))
        if project_id:
            cleanup_steps.append(("projects", "id", project_id))
        if team_id:
            # team_members.team_id -> teams.id is ON DELETE RESTRICT in migration 003
            cleanup_steps.append(("team_members", "team_id", team_id))
            cleanup_steps.append(("teams", "id", team_id))
        for rid in registration_ids:
            cleanup_steps.append(("participant_registrations", "id", rid))
        for pid in participant_ids:
            cleanup_steps.append(("participants", "id", pid))

        for table_name, col, value in cleanup_steps:
            try:
                self.db.client.table(table_name).delete().eq(col, value).execute()
            except Exception as exc:
                logger.error(
                    "Failed to rollback %s row during registration cleanup (%s=%s): %s",
                    table_name,
                    col,
                    value,
                    type(exc).__name__,
                )

        if restore_leader_phone is not None:
            leader_pid, previous_phone = restore_leader_phone
            try:
                self.db.participants.update(leader_pid, {"phone": previous_phone})
            except Exception as exc:
                logger.error(
                    "Failed to restore participants.phone during registration cleanup (id=%s): %s",
                    leader_pid,
                    type(exc).__name__,
                )

    def validate_registration_prereqs(
        self,
        current_user: dict[str, Any],
        *,
        team_name: str,
        team_size: int,
        members: list[dict[str, str]],
        project_title: str,
        domain_value: str,
        problem_statement: str,
    ) -> dict[str, Any]:
        """
        Validate role, required fields, team size, active domain, open hackathon
        window, duplicate leader registration, and optional member identity before
        persisting multipart uploads or writing database records.
        """
        assert_role(current_user, "participant", "admin")
        leader_profile_id = str(current_user["id"]).strip()
        if not leader_profile_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authenticated user identity is missing.",
            )

        required_text = {
            "Team name": team_name,
            "Project title": project_title,
            "Project domain": domain_value,
            "Problem statement": problem_statement,
        }
        for label, value in required_text.items():
            if not str(value or "").strip():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"{label} cannot be blank.",
                )

        if len(members) >= MAX_TEAM_SIZE or team_size < 1 or team_size > MAX_TEAM_SIZE:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Maximum team size is 2 participants, including the team leader "
                    "(1 leader, or 1 leader + 1 member)."
                ),
            )
        if team_size != 1 + len(members):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Team size ({team_size}) must match 1 leader plus {len(members)} additional member(s).",
            )

        domain_row = self.resolve_active_domain(domain_value)
        hackathon_row = self._resolve_hackathon_for_registration()

        existing_leader = self.db.participants.get_by_profile_id(leader_profile_id)
        if existing_leader:
            existing_memberships = self.db.team_members.list_for_participant(
                str(existing_leader["id"])
            )
            if existing_memberships:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="You have already registered a team.",
                )

        require_available_name(self.db.client, team_name)
        validated_members: list[tuple[str, dict[str, Any] | None, str]] = []
        for member in members:
            member_email = str(member.get("email") or "").strip().lower()
            member_phone = str(member.get("phone") or "").strip()
            if not str(member.get("name") or "").strip() or not member_email:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Each team member must include a valid name and email address.",
                )
            member_profile_id, existing_member_part = self._validate_member_identity_for_team(
                member_email,
                leader_profile_id=leader_profile_id,
            )
            validated_members.append((member_profile_id, existing_member_part, member_phone))

        return {
            "leader_profile_id": leader_profile_id,
            "domain_row": domain_row,
            "hackathon_row": hackathon_row,
            "existing_leader": existing_leader,
            "validated_members": validated_members,
        }

    def _resolve_default_evaluator(self) -> dict[str, Any]:
        """Resolve the single active SA-ZVERSE lead evaluator for auto-assignment."""
        evaluators = self.db.evaluators.list_all()
        if not evaluators:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="No active evaluator account is configured for automatic assignment.",
            )
        if len(evaluators) == 1:
            return evaluators[0]
        lead_matches = [
            ev
            for ev in evaluators
            if "lead" in str(ev.get("designation") or "").strip().lower()
        ]
        if len(lead_matches) == 1:
            return lead_matches[0]
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Multiple evaluators exist without a unique default lead evaluator.",
        )

    def ensure_default_evaluator_assignments(self, project_id: str) -> list[str]:
        """
        Idempotently assign `project_id` to the active default evaluator for both
        L1 and L2 without duplicating or modifying existing assignments.
        Returns the list of newly created assignment IDs (for transactional rollback).
        """
        default_evaluator = self._resolve_default_evaluator()
        evaluator_id = str(default_evaluator.get("id") or "").strip()
        if not evaluator_id:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Default evaluator record is missing an ID.",
            )

        existing = self.db.evaluator_assignments.list_for_project(project_id)
        existing_keys = {
            (str(row.get("evaluator_id") or "").strip(), str(row.get("evaluation_level") or "").strip())
            for row in existing
        }

        created_ids: list[str] = []
        for level in CONFIRMED_EVALUATION_LEVELS:
            if (evaluator_id, level) in existing_keys:
                continue
            row = self.db.evaluator_assignments.create(
                {
                    "evaluator_id": evaluator_id,
                    "project_id": project_id,
                    "evaluation_level": level,
                    "assignment_status": "assigned",
                }
            )
            if not row or not row.get("id"):
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Failed to create automatic {level} evaluator assignment.",
                )
            created_ids.append(str(row["id"]))
        return created_ids

    def register_team_and_project(
        self,
        current_user: dict[str, Any],
        *,
        team_name: str,
        team_size: int,
        college_name: str,
        department: str,
        leader_phone: str,
        members: list[dict[str, str]],
        project_title: str,
        domain_value: str,
        problem_statement: str,
        objectives: str,
        technologies: str,
        github_url: str,
        website_url: str = "",
        demo_video_url: str | None,
        drive_file_id: str | None,
        arch_json: list[dict[str, Any]],
        docs_json: list[dict[str, Any]],
        support_json: list[dict[str, Any]],
        folder_record: dict[str, Any] | None = None,
        prefetched_prereqs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Create participant, registration, team, team_members (max 2), project,
        project_submissions, project_links, and project_documents in Supabase mode.
        Validates everything before writing and rolls back in reverse FK order on error.
        """
        prereqs = prefetched_prereqs or self.validate_registration_prereqs(
            current_user,
            team_name=team_name,
            team_size=team_size,
            members=members,
            project_title=project_title,
            domain_value=domain_value,
            problem_statement=problem_statement,
        )
        leader_profile_id = prereqs["leader_profile_id"]
        domain_row = prereqs["domain_row"]
        hackathon_row = prereqs["hackathon_row"]
        hackathon_id = str(hackathon_row["id"])

        created_participant_ids: list[str] = []
        created_registration_ids: list[str] = []
        created_team_id: str | None = None
        created_project_id: str | None = None
        created_submission_id: str | None = None
        created_link_ids: list[str] = []
        created_document_ids: list[str] = []
        created_assignment_ids: list[str] = []
        restore_leader_phone: tuple[str, Any] | None = None

        with leader_registration_lock(leader_profile_id):
            existing_leader = self.db.participants.get_by_profile_id(leader_profile_id)
            if existing_leader:
                existing_memberships = self.db.team_members.list_for_participant(
                    str(existing_leader["id"])
                )
                if existing_memberships:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="You have already registered a team.",
                    )

            validated_members = prereqs["validated_members"]
            reg_code = f"REG-2026-{secrets.token_hex(4).upper()}"
            now_iso = utc_now_iso()
            has_drive_video = bool(demo_video_url and drive_file_id)
            is_external_drive_video = bool(
                demo_video_url and "drive.google.com" in demo_video_url.lower()
            )
            tech_stack = [
                item.strip() for item in str(technologies or "").split(",") if item.strip()
            ]

            try:
                leader_participant = existing_leader
                if not leader_participant:
                    leader_participant = self.db.participants.create(
                        {
                            "profile_id": leader_profile_id,
                            "phone": leader_phone.strip() or None,
                        }
                    )
                    if not leader_participant:
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Failed to create participant record.",
                        )
                    created_participant_ids.append(str(leader_participant["id"]))
                elif leader_phone.strip() and leader_phone.strip() != str(
                    leader_participant.get("phone") or ""
                ):
                    previous_phone = leader_participant.get("phone")
                    self.db.participants.update(
                        str(leader_participant["id"]),
                        {"phone": leader_phone.strip()},
                    )
                    restore_leader_phone = (str(leader_participant["id"]), previous_phone)

                leader_participant_id = str(leader_participant["id"])
                leader_reg = self.db.participant_registrations.get_by_participant(
                    leader_participant_id
                )
                if not leader_reg:
                    leader_reg = self.db.participant_registrations.create(
                        {"participant_id": leader_participant_id, "status": "confirmed"}
                    )
                    if leader_reg and leader_reg.get("id"):
                        created_registration_ids.append(str(leader_reg["id"]))

                team_row = self.db.teams.create(
                    {
                        **named_team(team_name),
                        "college_name": college_name.strip(),
                        "department": department.strip(),
                        "registration_code": reg_code,
                    }
                )
                if not team_row or not team_row.get("id"):
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to save team record.",
                    )
                created_team_id = str(team_row["id"])

                with team_mutation_lock(created_team_id):
                    self.db.team_members.add_member(
                        {
                            "team_id": created_team_id,
                            "participant_id": leader_participant_id,
                            "member_role": "leader",
                        }
                    )
                    for member_profile_id, existing_member_part, member_phone in validated_members:
                        member_participant = existing_member_part
                        if not member_participant:
                            member_participant = self.db.participants.create(
                                {
                                    "profile_id": member_profile_id,
                                    "phone": member_phone or None,
                                }
                            )
                            if not member_participant:
                                raise HTTPException(
                                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                                    detail="Failed to create team member participant record.",
                                )
                            created_participant_ids.append(str(member_participant["id"]))
                        member_participant_id = str(member_participant["id"])
                        member_reg = self.db.participant_registrations.get_by_participant(
                            member_participant_id
                        )
                        if not member_reg:
                            member_reg = self.db.participant_registrations.create(
                                {"participant_id": member_participant_id, "status": "confirmed"}
                            )
                            if member_reg and member_reg.get("id"):
                                created_registration_ids.append(str(member_reg["id"]))
                        self.db.team_members.add_member(
                            {
                                "team_id": created_team_id,
                                "participant_id": member_participant_id,
                                "member_role": "member",
                            }
                        )

                project_row = self.db.projects.create(
                    {
                        "team_id": created_team_id,
                        "hackathon_id": hackathon_id,
                        "domain_id": str(domain_row["id"]),
                        "project_title": project_title.strip(),
                        "description": "",
                        "problem_statement": problem_statement.strip(),
                        "objectives": objectives.strip(),
                        "solution": "",
                        "tech_stack": tech_stack,
                        "ai_tools": [],
                    }
                )
                if not project_row or not project_row.get("id"):
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to save project record.",
                    )
                created_project_id = str(project_row["id"])

                sub_payload: dict[str, Any] = {
                    "project_id": created_project_id,
                    "video_url": demo_video_url,
                    "video_file_id": drive_file_id,
                    "source_video_url": demo_video_url if is_external_drive_video else None,
                    "copy_status": "submitted" if is_external_drive_video else "none",
                    "submission_status": "submitted" if has_drive_video else "draft",
                    "submitted_at": now_iso if has_drive_video else None,
                }
                if folder_record:
                    sub_payload["drive_folder_url"] = folder_record.get("folderUrl")
                    sub_payload["drive_folder_id"] = folder_record.get("folderId")
                    sub_payload["drive_folder_name"] = folder_record.get("folderName")
                    sub_payload["drive_folder_checklist"] = folder_record.get("checklist")
                    sub_payload["drive_folder_verified_at"] = folder_record.get("verifiedAt")

                submission_row = self.db.project_submissions.create(sub_payload)
                if not submission_row or not submission_row.get("id"):
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to save project submission record.",
                    )
                created_submission_id = str(submission_row["id"])

                if github_url.strip():
                    gh_link = self.db.project_links.create(
                        {
                            "project_id": created_project_id,
                            "link_type": "github",
                            "link_url": github_url.strip(),
                        }
                    )
                    if gh_link and gh_link.get("id"):
                        created_link_ids.append(str(gh_link["id"]))
                if website_url.strip():
                    web_link = self.db.project_links.create(
                        {
                            "project_id": created_project_id,
                            "link_type": "website",
                            "link_url": website_url.strip(),
                        }
                    )
                    if web_link and web_link.get("id"):
                        created_link_ids.append(str(web_link["id"]))
                if has_drive_video:
                    demo_link = self.db.project_links.create(
                        {
                            "project_id": created_project_id,
                            "link_type": "demo",
                            "link_url": str(demo_video_url),
                        }
                    )
                    if demo_link and demo_link.get("id"):
                        created_link_ids.append(str(demo_link["id"]))

                doc_groups = (
                    (docs_json, "report"),
                    (arch_json, "other"),
                    (support_json, "other"),
                )
                for entries, default_type in doc_groups:
                    for entry in entries:
                        if not isinstance(entry, dict):
                            continue
                        doc_url = str(entry.get("url") or "").strip()
                        if not doc_url:
                            continue
                        doc_row = self.db.project_documents.create(
                            {
                                "project_id": created_project_id,
                                "document_type": _classify_document_type(
                                    entry, default_type=default_type
                                ),
                                "document_url": doc_url,
                            }
                        )
                        if doc_row and doc_row.get("id"):
                            created_document_ids.append(str(doc_row["id"]))

                # Automatically assign newly registered project to the active default evaluator (L1 & L2).
                # Runs inside the same try/except rollback block so registration cannot silently stay unassigned.
                created_assignment_ids = self.ensure_default_evaluator_assignments(
                    created_project_id
                )

                return {
                    "message": "Team and project registration submitted successfully.",
                    "teamId": created_team_id,
                    "team_id": created_team_id,
                    "team_size": team_size,
                    "teamSize": str(team_size),
                    "registration_code": reg_code,
                    "project_id": created_project_id,
                    "hackathon_id": hackathon_id,
                    "domain_id": str(domain_row["id"]),
                    "demo_video_url": demo_video_url,
                    "drive_file_id": drive_file_id,
                    "stage_status": str(submission_row.get("submission_status") or "submitted"),
                }
            except Exception as exc:
                self._rollback_registration_rows(
                    assignment_ids=created_assignment_ids,
                    link_ids=created_link_ids,
                    document_ids=created_document_ids,
                    submission_id=created_submission_id,
                    project_id=created_project_id,
                    team_id=created_team_id,
                    registration_ids=created_registration_ids,
                    participant_ids=created_participant_ids,
                    restore_leader_phone=restore_leader_phone,
                )
                raise _safe_registration_http_error(
                    exc,
                    default_detail="Registration could not be saved due to a database error.",
                ) from exc

    def get_auth_profile_summary(self, current_user: dict[str, Any]) -> dict[str, Any]:
        assert_role(current_user, "participant", "admin")
        return {
            "id": str(current_user["id"]),
            "email": str(current_user.get("email") or ""),
            "fullName": str(current_user.get("full_name") or ""),
            "role": str(current_user.get("role") or "participant"),
            "roles": list(current_user.get("roles") or []),
            "accountStatus": current_user.get("account_status"),
            "signupTrigger": CONFIRMED_SIGNUP_TRIGGER_BEHAVIOR,
            "maxTeamSize": MAX_TEAM_SIZE,
        }

    def get_owned_team_ids(self, current_user: dict[str, Any]) -> set[str]:
        participant = self.db.participants.get_by_profile_id(str(current_user["id"]))
        if not participant:
            return set()
        return self.db.team_members.get_team_ids_for_participant(str(participant["id"]))

    def get_owned_team_bundle(
        self,
        current_user: dict[str, Any],
        team_id: str,
        *,
        owned_team_ids: Collection[str],
    ) -> dict[str, Any]:
        """Return confirmed team, members, and project — omits evaluator marks/scores."""
        assert_participant_owns_team(
            current_user,
            team_id,
            owned_team_ids=owned_team_ids,
        )
        team = self.db.teams.get_by_id(team_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )
        members = self.db.team_members.list_for_team(team_id)
        project = self.db.projects.get_by_team(team_id)
        return {
            "team": {
                "teamId": str(team["id"]),
                "teamName": str(team.get("team_name") or ""),
                "collegeName": str(team.get("college_name") or ""),
                "department": str(team.get("department") or ""),
                "memberCount": len(members),
                "maxTeamSize": MAX_TEAM_SIZE,
                "members": [
                    {
                        "participantId": str(m.get("participant_id") or ""),
                        "memberRole": str(m.get("member_role") or ""),
                        "joinedAt": m.get("joined_at"),
                    }
                    for m in members
                ],
            },
            "project": (
                {
                    "id": str(project["id"]),
                    "hackathonId": str(project.get("hackathon_id") or ""),
                    "projectTitle": str(project.get("project_title") or ""),
                    "description": str(project.get("description") or ""),
                    "problemStatement": str(project.get("problem_statement") or ""),
                    "solution": str(project.get("solution") or ""),
                    "techStack": project.get("tech_stack") or [],
                    "aiTools": project.get("ai_tools") or [],
                }
                if project
                else None
            ),
        }

    def get_published_results(self) -> dict[str, Any]:
        """
        Return ONLY officially published rankings (`admin_review_status == 'published'`).
        Never exposes draft, pending, submitted, approved, or rejected rankings,
        evaluator remarks, participant emails, or private Drive links.
        """
        all_rankings = self.db.rankings.list_all()
        published_rows = [
            row
            for row in all_rankings
            if str(row.get("admin_review_status") or "").strip().lower() == "published"
        ]
        if not published_rows:
            return {
                "published": False,
                "publishedAt": None,
                "message": "Results have not yet been officially announced. Please wait for the organizers.",
                "results": [],
            }

        projects = {str(p["id"]): p for p in self.db.projects.list_all() if p.get("id")}
        teams = {str(t["id"]): t for t in self.db.teams.list_all() if t.get("id")}
        domains = {str(d["id"]): d for d in self.db.domains.list_all() if d.get("id")}

        published_at_candidates = [
            str(r.get("published_at") or "").strip()
            for r in published_rows
            if r.get("published_at")
        ]
        latest_published_at = max(published_at_candidates) if published_at_candidates else None

        items: list[dict[str, Any]] = []
        for row in published_rows:
            pid = str(row.get("project_id") or "")
            proj = projects.get(pid) or {}
            tid = str(proj.get("team_id") or "")
            team = teams.get(tid) or {}
            dom = domains.get(str(proj.get("domain_id") or "")) or {}
            raw_rank = row.get("final_rank")
            if raw_rank is None:
                raw_rank = row.get("rank_position")
            try:
                rank_num = int(raw_rank) if raw_rank is not None else 999999
            except (TypeError, ValueError):
                rank_num = 999999
            score_val = row.get("total_score")
            items.append(
                {
                    "rank": rank_num if rank_num != 999999 else None,
                    "teamId": tid,
                    "teamName": str(team.get("team_name") or ""),
                    "college": str(team.get("college_name") or ""),
                    "projectTitle": str(proj.get("project_title") or ""),
                    "domain": str(dom.get("name") or ""),
                    "totalScore": float(score_val) if score_val is not None else None,
                    "resultStatus": "Published",
                }
            )
        items.sort(key=lambda r: (r["rank"] if r["rank"] is not None else 999999, r["teamName"].lower()))

        return {
            "published": True,
            "publishedAt": latest_published_at,
            "message": "Official results published.",
            "results": items,
        }

    def get_dashboard(
        self,
        current_user: dict[str, Any],
        *,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        assert_role(current_user, "participant", "admin")
        owned_team_ids = self.get_owned_team_ids(current_user)
        target_team_id = team_id or (sorted(owned_team_ids)[0] if owned_team_ids else "")

        if team_id:
            team_exists = self.db.teams.get_by_id(team_id)
            if not team_exists:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Team not found.",
                )
            assert_participant_owns_team(
                current_user,
                team_id,
                owned_team_ids=owned_team_ids,
            )

        if not target_team_id:
            return {
                "teamId": "",
                "team_id": "",
                "stage_status": "pending",
                "team": None,
                "project": None,
                "statuses": {
                    "teamRegistration": "pending",
                    "projectSubmission": "pending",
                    "level1Evaluation": "pending",
                    "level2Ranking": "pending",
                    "finalResults": "pending",
                },
                "notifications": [],
            }

        with ThreadPoolExecutor(max_workers=4) as executor:
            team_fut = executor.submit(self.db.teams.get_by_id, target_team_id)
            members_fut = executor.submit(self.db.team_members.list_for_team, target_team_id)
            project_fut = executor.submit(self.db.projects.get_by_team, target_team_id)
            notif_fut = executor.submit(
                self.db.notifications.list_for_user, str(current_user["id"])
            )
            team = team_fut.result()
            if not team:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Team not found.",
                )
            members = members_fut.result()
            project = project_fut.result()
            raw_notifications = notif_fut.result()

        serialized_members = []
        leader_name = ""
        leader_phone = ""
        for m in members:
            participant = self.db.participants.get_by_id(str(m.get("participant_id") or ""))
            profile = (
                self.db.profiles.get_by_id(str(participant["profile_id"]))
                if participant
                else None
            )
            full_name = str((profile or {}).get("full_name") or "")
            phone = str((participant or {}).get("phone") or "")
            role_label = str(m.get("member_role") or "member")
            if role_label == "leader":
                leader_name = full_name
                leader_phone = phone
            else:
                serialized_members.append(
                    {"name": full_name, "email": "", "phone": phone, "memberRole": role_label}
                )

        submission = None
        documents: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        is_locked = False
        lock_reason = ""
        eval_stage = "pending"
        level2_stage = "pending"
        domain_name = ""
        if project:
            project_id = str(project["id"])
            domain_id = str(project.get("domain_id") or "")

            def _safe_domain() -> str:
                if not domain_id:
                    return ""
                try:
                    return _get_cached_domain_name(self.db, domain_id)
                except Exception as exc:
                    logger.warning(
                        "Failed to resolve domain name for project %s (domain_id=%s): %s",
                        project_id,
                        domain_id,
                        type(exc).__name__,
                    )
                    return ""

            def _safe_ranking() -> dict[str, Any] | None:
                try:
                    return self.db.rankings.get_by_project(project_id)
                except Exception as exc:
                    logger.warning(
                        "Failed to resolve ranking status for project %s: %s",
                        project_id,
                        type(exc).__name__,
                    )
                    return None

            with ThreadPoolExecutor(max_workers=6) as executor:
                sub_fut = executor.submit(self.db.project_submissions.get_by_project, project_id)
                docs_fut = executor.submit(self.db.project_documents.list_for_project, project_id)
                links_fut = executor.submit(self.db.project_links.list_for_project, project_id)
                domain_fut = executor.submit(_safe_domain)
                eval_fut = executor.submit(_find_project_evaluation_and_lock, self.db, project_id)
                ranking_fut = executor.submit(_safe_ranking)

                submission = sub_fut.result()
                documents = docs_fut.result()
                links = links_fut.result()
                domain_name = domain_fut.result()
                _, ev, is_locked, lock_reason = eval_fut.result()
                ranking = ranking_fut.result()

            if ev:
                eval_stage = (
                    "completed"
                    if str(ev.get("evaluation_status") or "") == "finalized"
                    else "in_progress"
                )
            if ranking:
                level2_stage = (
                    "completed" if bool(ranking.get("submitted_to_admin")) else "in_progress"
                )
        has_video = bool(
            submission and (submission.get("video_url") or submission.get("video_file_id"))
        )
        raw_copy_status = str((submission or {}).get("copy_status") or "none").strip().lower()
        copied_to_organizer = bool(
            submission
            and (
                raw_copy_status == "copied"
                or submission.get("copied_file_id")
                or submission.get("copied_file_url")
            )
        )
        video_submission_status = (
            "copied"
            if copied_to_organizer
            else "failed"
            if raw_copy_status == "failed"
            else "submitted"
            if has_video
            else "pending"
        )

        return {
            "teamId": target_team_id,
            "team_id": target_team_id,
            "stage_status": str((submission or {}).get("submission_status") or "pending"),
            "demoVideoLocked": is_locked,
            "demoVideoLockReason": lock_reason,
            "demoVideoSubmissionStatus": video_submission_status,
            "demoVideoCopiedToOrganizer": copied_to_organizer,
            "demoVideoAccessVerified": bool(copied_to_organizer) if has_video else None,
            "team": {
                "teamId": target_team_id,
                "teamName": str(team.get("team_name") or ""),
                "teamSize": str(len(members)),
                "maxTeamSize": MAX_TEAM_SIZE,
                "collegeName": str(team.get("college_name") or ""),
                "department": str(team.get("department") or ""),
                "leaderName": leader_name,
                "leaderEmail": "",
                "leaderPhone": leader_phone,
                "members": serialized_members,
            },
            "project": (
                _build_legacy_compat_project_dict(
                    project,
                    submission=submission,
                    documents=documents,
                    links=links,
                    file_route_prefix="/api/participant/files",
                    domain_name=domain_name,
                )
                if project
                else None
            ),
            "statuses": {
                "teamRegistration": "completed",
                "projectSubmission": (
                    "completed"
                    if submission
                    and str(submission.get("submission_status") or "")
                    in {"submitted", "under_review", "evaluated"}
                    else "in_progress"
                    if project
                    else "pending"
                ),
                "level1Evaluation": eval_stage,
                "level2Ranking": level2_stage,
                "finalResults": "pending",
            },
            "notifications": [
                {
                    "id": str(n["id"]),
                    "category": str(n.get("notification_type") or "general"),
                    "title": str(n.get("title") or ""),
                    "message": str(n.get("message") or ""),
                    "createdAt": n.get("created_at"),
                }
                for n in raw_notifications
            ],
        }

    async def submit_final_project(
        self,
        current_user: dict[str, Any],
        *,
        settings: Settings,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Validate all required persisted fields and transition an existing
        participant `project_submissions` row from `draft` to `submitted`,
        populating `submitted_at`. Never creates duplicate rows or modifies
        evaluator assignments, evaluation scores, or Drive permissions.
        """
        target_team_id, project_id = self.require_writable_demo_video_target(
            current_user, team_id=team_id
        )
        team = self.db.teams.get_by_id(target_team_id) or {}
        project = self.db.projects.get_by_id(project_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No project exists for this team yet.",
            )
        submission = self.db.project_submissions.get_by_project(project_id)
        if not submission:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "message": "Complete your demo video submission before final submission.",
                    "missingFields": ["Demo video"],
                },
            )
        current_status = str(submission.get("submission_status") or "draft").strip().lower()
        if current_status in {"submitted", "under_review", "evaluated"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This project has already been submitted.",
            )

        missing_fields: list[str] = []
        if not str(team.get("team_name") or "").strip():
            missing_fields.append("Team name")
        if not str(project.get("project_title") or "").strip():
            missing_fields.append("Project title")
        if not str(project.get("domain_id") or "").strip():
            missing_fields.append("Project domain")
        if not str(project.get("problem_statement") or "").strip():
            missing_fields.append("Problem statement")
        if not str(project.get("objectives") or "").strip():
            missing_fields.append("Objectives")
        tech_stack = project.get("tech_stack")
        if isinstance(tech_stack, list):
            has_tech = any(str(item or "").strip() for item in tech_stack)
        else:
            has_tech = bool(str(tech_stack or "").strip())
        if not has_tech:
            missing_fields.append("Technologies and tools")
        video_url = str(submission.get("source_video_url") or submission.get("video_url") or "").strip()
        try:
            extract_google_drive_file_id(video_url)
        except ValueError:
            missing_fields.append("Demo video URL")

        if missing_fields:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "message": "Complete all required fields before submitting your project: "
                    + ", ".join(missing_fields)
                    + ".",
                    "missingFields": missing_fields,
                },
            )

        if uses_hosted_storage(settings):
            reports = [
                {"url": doc.get("document_url")}
                for doc in self.db.project_documents.list_for_project(project_id)
                if doc.get("document_type") == "report"
            ]
            await check_project_files(self.db.client, extract_google_drive_file_id(video_url), reports)

        now = utc_now_iso()
        updated = self.db.project_submissions.update_video(
            submission,
            {
                "submission_status": "submitted",
                "submitted_at": now,
                "updated_at": now,
            },
        )
        if not updated:
            raise HTTPException(
                status_code=409,
                detail="Submission changed. Refresh before trying again.",
            )
        return {
            "teamId": target_team_id,
            "projectId": project_id,
            "submissionId": str(updated.get("id") or submission["id"]),
            "submissionStatus": str(updated.get("submission_status") or "submitted"),
            "submittedAt": updated.get("submitted_at") or now,
            "message": "Project submitted successfully.",
        }

    def require_writable_demo_video_target(
        self,
        current_user: dict[str, Any],
        *,
        team_id: str | None = None,
    ) -> tuple[str, str]:
        """Verify participant ownership, project existence, and unlocked evaluation before any Drive copy."""
        assert_role(current_user, "participant", "admin")
        owned_team_ids = self.get_owned_team_ids(current_user)
        target_team_id = team_id or (sorted(owned_team_ids)[0] if owned_team_ids else "")
        if not target_team_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Complete team and project registration before submitting a demo video URL.",
            )
        team = self.db.teams.get_by_id(target_team_id)
        if not team:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
        assert_participant_owns_team(
            current_user,
            target_team_id,
            owned_team_ids=owned_team_ids,
        )

        project = self.db.projects.get_by_team(target_team_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No project submission record exists for this team yet.",
            )
        project_id = str(project["id"])
        _, _, is_locked, lock_reason = _find_project_evaluation_and_lock(self.db, project_id)
        if is_locked:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=lock_reason)
        return target_team_id, project_id

    def check_video_edit(self, project_id: str, url: str, *, copy_retry: bool = False):
        row = self.db.project_submissions.get_by_project(project_id)
        if row and row.get("submission_status") != "draft":
            if not (copy_retry and row.get("submission_status") == "submitted"
                    and row.get("source_video_url") == url):
                raise HTTPException(status_code=409, detail="This submission is locked. The video link cannot be changed.")
        return row

    def record_demo_video_copy_failure(
        self,
        current_user: dict[str, Any],
        *,
        demo_video_url: str,
        team_id: str | None = None,
    ) -> None:
        """
        Safely record `copy_status='failed'` on the team's `project_submissions`
        row without overwriting an existing verified organizer copy.
        """
        _, project_id = self.require_writable_demo_video_target(
            current_user, team_id=team_id
        )
        existing_sub = self.check_video_edit(project_id, demo_video_url, copy_retry=True)
        if existing_sub:
            existing_status = str(existing_sub.get("copy_status") or "").strip().lower()
            has_existing_copy = (
                existing_status == "copied"
                or bool(existing_sub.get("copied_file_id"))
                or bool(existing_sub.get("copied_file_url"))
            )
            if has_existing_copy:
                # Preserve the working verified copy if a replacement attempt fails.
                return
            self.db.project_submissions.update_video(
                existing_sub,
                {
                    "source_video_url": demo_video_url,
                    "copy_status": "failed",
                    "copied_file_id": None,
                    "copied_file_url": None,
                    "copied_at": None,
                },
            )
        else:
            self.db.project_submissions.create(
                {
                    "project_id": project_id,
                    "source_video_url": demo_video_url,
                    "copy_status": "failed",
                    "copied_file_id": None,
                    "copied_file_url": None,
                    "copied_at": None,
                    "submission_status": "draft",
                }
            )

    def save_demo_video_url(
        self,
        current_user: dict[str, Any],
        *,
        demo_video_url: str,
        stored_file_id: str,
        team_id: str | None = None,
        copied_to_organizer: bool = False,
        copied_file_id: str | None = None,
        copied_file_name: str | None = None,
        copied_file_url: str = "",
        organizer_folder_id: str = "",
        copied_at: str | None = None,
    ) -> dict[str, Any]:
        target_team_id, project_id = self.require_writable_demo_video_target(
            current_user, team_id=team_id
        )

        persisted_copy_status = "copied" if copied_to_organizer else "submitted"
        effective_copied_file_id = (
            str(copied_file_id or stored_file_id or "").strip()
            if copied_to_organizer
            else ""
        )
        effective_copied_file_url = (
            str(copied_file_url or "").strip() if copied_to_organizer else ""
        )
        persisted_copied_at = (
            str(copied_at or utc_now_iso()) if copied_to_organizer else None
        )
        response_updated_at = persisted_copied_at or utc_now_iso()
        effective_stored_file_id = effective_copied_file_id or stored_file_id

        existing_sub = self.check_video_edit(project_id, demo_video_url, copy_retry=copied_to_organizer)
        submission_updates: dict[str, Any] = {
            "video_url": demo_video_url,
            "video_file_id": effective_stored_file_id,
            "source_video_url": demo_video_url,
            "copy_status": persisted_copy_status,
            "copied_file_id": effective_copied_file_id or None,
            "copied_file_url": effective_copied_file_url or None,
            "copied_at": persisted_copied_at,
        }
        if copied_to_organizer and copied_file_name:
            submission_updates["copied_file_name"] = str(copied_file_name)

        if existing_sub:
            if not self.db.project_submissions.update_video(existing_sub, submission_updates):
                raise HTTPException(status_code=409, detail="Submission changed. Refresh before trying again.")
        else:
            self.db.project_submissions.create(
                {
                    "project_id": project_id,
                    **submission_updates,
                    "submission_status": "draft",
                }
            )

        existing_links = self.db.project_links.list_for_project(project_id)
        demo_link = next((l for l in existing_links if l.get("link_type") == "demo"), None)
        if demo_link:
            self.db.project_links.update(str(demo_link["id"]), {"link_url": demo_video_url})
        else:
            self.db.project_links.create(
                {
                    "project_id": project_id,
                    "link_type": "demo",
                    "link_url": demo_video_url,
                }
            )

        organizer_video_copy = (
            {
                "type": "organizer_video_copy",
                "fileId": effective_copied_file_id,
                "copiedFileId": effective_copied_file_id,
                "copiedFileName": str(copied_file_name or ""),
                "copiedFileUrl": effective_copied_file_url,
                "sourceVideoUrl": demo_video_url,
                "organizerFolderId": str(organizer_folder_id or ""),
                "copyStatus": persisted_copy_status,
                "copiedAt": persisted_copied_at,
            }
            if copied_to_organizer
            else None
        )

        return {
            "message": (
                "Demo video verified and copied into the organizer Google Drive folder."
                if copied_to_organizer
                else "Google Drive demo video URL saved successfully."
            ),
            "teamId": target_team_id,
            "team_id": target_team_id,
            "projectId": project_id,
            "demoVideoUrl": demo_video_url,
            "demo_video_url": demo_video_url,
            "sourceVideoUrl": demo_video_url,
            "driveFileId": effective_stored_file_id,
            "drive_file_id": effective_stored_file_id,
            "copiedFileId": effective_copied_file_id,
            "copiedFileUrl": effective_copied_file_url,
            "organizerFolderId": str(organizer_folder_id or ""),
            "organizerVideoCopy": organizer_video_copy,
            "copiedAt": persisted_copied_at,
            "copiedToOrganizer": copied_to_organizer,
            "previewUrl": build_drive_preview_url(effective_stored_file_id),
            "status": persisted_copy_status,
            "copyStatus": persisted_copy_status,
            "accessVerified": copied_to_organizer,
            "accessibilityNote": (
                "Video verified and copied into the organizer Google Drive folder."
                if copied_to_organizer
                else "URL format validated and saved. Ensure reviewers have Viewer permission in Google Drive."
            ),
            "evaluationLocked": False,
            "updatedAt": response_updated_at,
        }

    def find_authorized_project_for_file(
        self,
        current_user: dict[str, Any],
        file_id: str,
        *,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        assert_role(current_user, "participant", "admin")
        owned_team_ids = self.get_owned_team_ids(current_user)
        projects = (
            [p for p in [self.db.projects.get_by_team(team_id)] if p]
            if team_id
            else self.db.projects.list_all()
        )
        matches = []
        for proj in projects:
            pid = str(proj["id"])
            sub = self.db.project_submissions.get_by_project(pid)
            docs = self.db.project_documents.list_for_project(pid)
            links = self.db.project_links.list_for_project(pid)
            if _submission_or_assets_match_file(
                file_id, submission=sub, documents=docs, links=links
            ):
                matches.append((proj, sub))

        if not matches:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Requested file ID does not belong to any registered project.",
            )

        for proj, sub in matches:
            tid = str(proj["team_id"])
            if is_admin(current_user) or tid in owned_team_ids:
                return {
                    "id": str(proj["id"]),
                    "team_id": tid,
                    "drive_file_id": (sub or {}).get("video_file_id"),
                    "demo_video_url": (sub or {}).get("video_url"),
                }

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access another team's project files.",
        )

    def assert_team_has_capacity(self, team_id: str) -> int:
        with team_mutation_lock(team_id):
            count = self.db.team_members.count_for_team(team_id)
            if count >= MAX_TEAM_SIZE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=TEAM_FULL_ERROR_MESSAGE,
                )
            return count

    def add_member_by_participant_id(
        self,
        current_user: dict[str, Any],
        team_id: str,
        participant_id: str,
    ) -> dict[str, Any]:
        """Allow team leader (or admin) to add a participant record (max 2 total)."""
        assert_role(current_user, "participant", "admin")
        team = self.db.teams.get_by_id(team_id)
        if not team:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
        if not is_admin(current_user):
            caller = self.db.participants.get_by_profile_id(str(current_user["id"]))
            members = self.db.team_members.list_for_team(team_id)
            if not caller or not any(
                str(m.get("participant_id")) == str(caller["id"])
                and str(m.get("member_role")) == "leader"
                for m in members
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the team leader or an admin can add members to this team.",
                )
        try:
            inserted = self.db.team_members.add_member(
                {
                    "team_id": team_id,
                    "participant_id": participant_id,
                    "member_role": "member",
                }
            )
        except TeamSizeLimitError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
        return inserted or {}

    def add_member_by_email(
        self,
        current_user: dict[str, Any],
        team_id: str,
        *,
        name: str,
        email: str,
        phone: str = "",
    ) -> dict[str, Any]:
        """
        Allow the authenticated team leader (or admin) to add a second registered
        participant account by email, enforcing ownership, evaluation locks,
        duplicate-membership checks, and MAX_TEAM_SIZE = 2.
        """
        assert_role(current_user, "participant", "admin")
        cleaned_name = str(name or "").strip()
        cleaned_email = str(email or "").strip().lower()
        cleaned_phone = str(phone or "").strip()
        if not cleaned_name or not cleaned_email:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Member name and email address are required.",
            )

        with team_mutation_lock(team_id):
            team = self.db.teams.get_by_id(team_id)
            if not team:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Team not found."
                )

            members = self.db.team_members.list_for_team(team_id)
            if not is_admin(current_user):
                caller = self.db.participants.get_by_profile_id(str(current_user["id"]))
                if not caller or not any(
                    str(m.get("participant_id")) == str(caller["id"])
                    and str(m.get("member_role") or "").lower() == "leader"
                    for m in members
                ):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Only the team leader or an admin can add members to this team.",
                    )

            project = self.db.projects.get_by_team(team_id)
            self._require_registration_open_for_team(team_id, project=project)
            if project:
                _, _, is_locked, lock_reason = _find_project_evaluation_and_lock(
                    self.db, str(project["id"])
                )
                if is_locked:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=lock_reason,
                    )

            if len(members) >= MAX_TEAM_SIZE:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=TEAM_FULL_ERROR_MESSAGE,
                )

            leader_row = next(
                (m for m in members if str(m.get("member_role") or "").lower() == "leader"),
                None,
            )
            leader_profile_id: str | None = None
            if leader_row:
                leader_part = self.db.participants.get_by_id(str(leader_row.get("participant_id") or ""))
                if leader_part:
                    leader_profile_id = str(leader_part.get("profile_id") or "")

            member_profile_id, existing_member_part = self._validate_member_identity_for_team(
                cleaned_email,
                leader_profile_id=leader_profile_id,
                target_team_id=team_id,
            )

            created_participant_id: str | None = None
            created_registration_id: str | None = None
            try:
                member_participant = existing_member_part
                if not member_participant:
                    member_participant = self.db.participants.create(
                        {
                            "profile_id": member_profile_id,
                            "phone": cleaned_phone or None,
                        }
                    )
                    if not member_participant or not member_participant.get("id"):
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Failed to create participant record for team member.",
                        )
                    created_participant_id = str(member_participant["id"])
                member_participant_id = str(member_participant["id"])

                member_reg = self.db.participant_registrations.get_by_participant(
                    member_participant_id
                )
                if not member_reg:
                    member_reg = self.db.participant_registrations.create(
                        {"participant_id": member_participant_id, "status": "confirmed"}
                    )
                    if member_reg and member_reg.get("id"):
                        created_registration_id = str(member_reg["id"])

                self.db.team_members.add_member(
                    {
                        "team_id": team_id,
                        "participant_id": member_participant_id,
                        "member_role": "member",
                    }
                )
            except Exception as exc:
                if created_registration_id:
                    try:
                        self.db.client.table("participant_registrations").delete().eq(
                            "id", created_registration_id
                        ).execute()
                    except Exception as cleanup_exc:
                        logger.error(
                            "Failed to rollback participant_registrations row during add_member cleanup (id=%s): %s",
                            created_registration_id,
                            type(cleanup_exc).__name__,
                        )
                if created_participant_id:
                    try:
                        self.db.client.table("participants").delete().eq(
                            "id", created_participant_id
                        ).execute()
                    except Exception as cleanup_exc:
                        logger.error(
                            "Failed to rollback participants row during add_member cleanup (id=%s): %s",
                            created_participant_id,
                            type(cleanup_exc).__name__,
                        )
                raise _safe_registration_http_error(
                    exc,
                    default_detail="Failed to add team member due to a database error.",
                ) from exc

            new_team_size = self.db.team_members.count_for_team(team_id)
            return {
                "message": "Team member added successfully.",
                "teamId": team_id,
                "team_id": team_id,
                "teamSize": str(new_team_size),
                "team_size": new_team_size,
                "member": {
                    "participantId": member_participant_id,
                    "name": cleaned_name,
                    "email": cleaned_email,
                    "phone": cleaned_phone,
                    "memberRole": "member",
                },
            }

    def accept_invitation(
        self,
        current_user: dict[str, Any],
        invitation_id: str,
        *,
        expected_team_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Accept a pending invitation using confirmed migration `003` columns
        (`id`, `team_id`, `participant_id`, `status`, `created_at`, `responded_at`)
        under deterministic lock ordering (`invitation` -> `team`) and max-size-2 checks.
        """
        assert_role(current_user, "participant", "admin")
        with invitation_mutation_lock(invitation_id):
            inv = self.db.team_invitations.get_by_id(invitation_id)
            if not inv:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Team invitation not found.",
                )
            target_team_id = str(inv.get("team_id") or "")
            if expected_team_id and target_team_id != expected_team_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invitation does not belong to the requested team.",
                )

            with team_mutation_lock(target_team_id):
                inv = self.db.team_invitations.get_by_id(invitation_id)
                if not inv:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Team invitation not found.",
                    )
                if not is_admin(current_user):
                    caller = self.db.participants.get_by_profile_id(str(current_user["id"]))
                    if not caller or str(inv.get("participant_id")) != str(caller["id"]):
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail="You do not have permission to accept another participant's invitation.",
                        )
                if str(inv.get("status") or "").lower() != "pending":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"Invitation can no longer be accepted (status: {inv.get('status')}).",
                    )

                self._require_registration_open_for_team(target_team_id)

                invited_pid = str(inv["participant_id"])
                existing_memberships = self.db.team_members.list_for_participant(invited_pid)
                if existing_memberships:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This participant already belongs to a team.",
                    )

                try:
                    self.db.team_members.add_member(
                        {
                            "team_id": target_team_id,
                            "participant_id": invited_pid,
                            "member_role": "member",
                        }
                    )
                except TeamSizeLimitError as exc:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT, detail=str(exc)
                    ) from exc

                now = utc_now_iso()
                self.db.team_invitations.update_status(
                    invitation_id, "accepted", responded_at=now
                )
                member_count = self.db.team_members.count_for_team(target_team_id)
                return {
                    "message": "Team invitation accepted successfully.",
                    "invitationId": invitation_id,
                    "invitation_id": invitation_id,
                    "teamId": target_team_id,
                    "team_id": target_team_id,
                    "teamSize": str(member_count),
                    "team_size": member_count,
                    "status": "accepted",
                    "respondedAt": now,
                }


class EvaluatorSupabaseAdapter:
    """Evaluator adapter strictly enforcing `evaluator_assignments` scoping."""

    def __init__(self, db: TeammateDatabase) -> None:
        self.db = db

    def build_evaluator_identity(self, current_user: dict[str, Any]) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        full_name = str(
            current_user.get("full_name") or current_user.get("username") or "Evaluator"
        )
        initials = "".join(part[0].upper() for part in full_name.split()[:2] if part) or "EV"
        return {
            "id": str(current_user["id"]),
            "name": full_name,
            "email": str(current_user.get("email") or ""),
            "username": str(current_user.get("username") or current_user.get("email") or ""),
            "role": str(current_user.get("role") or "evaluator"),
            "roles": list(current_user.get("roles") or []),
            "initials": initials,
            "evaluationLevels": list(CONFIRMED_EVALUATION_LEVELS),
            "accessLevels": [map_db_level_to_ui(lvl) for lvl in CONFIRMED_EVALUATION_LEVELS],
        }

    def _get_scoped_assignments(self, current_user: dict[str, Any]) -> list[dict[str, Any]]:
        if is_admin(current_user):
            return self.db.evaluator_assignments.list_all()
        evaluator = self.db.evaluators.get_by_profile_id(str(current_user["id"]))
        if not evaluator:
            return []
        return self.db.evaluator_assignments.list_for_evaluator(str(evaluator["id"]))

    def _require_team_assignment(
        self, current_user: dict[str, Any], team_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        team = self.db.teams.get_by_id(team_id)
        if not team:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")
        project = self.db.projects.get_by_team(team_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No project has been submitted for this team yet.",
            )
        pid = str(project["id"])
        assignments = self._get_scoped_assignments(current_user)
        l1 = next(
            (
                a
                for a in assignments
                if str(a.get("project_id")) == pid and str(a.get("evaluation_level")) == "L1"
            ),
            next((a for a in assignments if str(a.get("project_id")) == pid), None),
        )
        if not l1 and not is_admin(current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not assigned to evaluate or access this team's project.",
            )
        if not l1:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No evaluator assignment exists for this project.",
            )
        return project, l1

    def get_active_rubric(self) -> dict[str, Any]:
        now = time.monotonic()
        with _LOOKUP_CACHE_LOCK:
            try:
                cached = _RUBRIC_CACHE.get(self.db.client)
                if cached and cached[0] > now:
                    return cached[1]
            except TypeError:
                pass
        rv = self.db.rubric_versions.get_active()
        if not rv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No rubric version is configured.",
            )
        criteria = self.db.evaluation_criteria.list_for_rubric(str(rv["id"]))
        total = sum(int(c.get("max_marks") or 0) for c in criteria)
        payload = {
            "id": str(rv["id"]),
            "versionNumber": rv.get("version_number"),
            "name": str(rv.get("rubric_name") or ""),
            "approvalStatus": str(rv.get("approval_status") or ""),
            "totalMarks": total,
            "criteria": [
                {
                    "id": _slug_criterion_name(str(c.get("criterion_name") or "")),
                    "criterionId": str(c["id"]),
                    "label": str(c.get("criterion_name") or ""),
                    "description": str(c.get("description") or ""),
                    "maxMarks": int(c.get("max_marks") or 0),
                    "displayOrder": int(c.get("display_order") or 0),
                }
                for c in criteria
            ],
        }
        with _LOOKUP_CACHE_LOCK:
            try:
                _RUBRIC_CACHE[self.db.client] = (now + _LOOKUP_CACHE_TTL_SECONDS, payload)
            except TypeError:
                pass
        return payload

    def get_notifications(self, current_user: dict[str, Any]) -> list[dict[str, Any]]:
        assert_role(current_user, "evaluator", "admin")
        rows = self.db.notifications.list_for_user(str(current_user["id"]))
        return [
            {
                "id": str(n["id"]),
                "title": str(n.get("title") or ""),
                "detail": str(n.get("message") or ""),
                "type": str(n.get("notification_type") or "general"),
                "isRead": bool(n.get("is_read")),
                "timestamp": n.get("created_at"),
            }
            for n in rows
        ]

    def list_assigned_teams(
        self,
        current_user: dict[str, Any],
        *,
        assigned_team_ids: Collection[str] | None,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        assert_role(current_user, "evaluator", "admin")
        if assigned_team_ids is None:
            fail_closed_assignments_unconfigured()
        all_teams = self.db.list_teams_with_member_counts(page_size=page_size)
        return filter_teams_for_user(
            current_user,
            all_teams,
            assigned_team_ids=assigned_team_ids,
            team_id_key="teamId",
        )

    def list_assigned_teams_paginated(
        self,
        current_user: dict[str, Any],
        *,
        search: str | None = None,
        domain: str | None = None,
        submission_status: str | None = None,
        evaluation_status: str | None = None,
        sort: str | None = "id",
        page: int = 1,
        page_size: int = 100,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        with ThreadPoolExecutor(max_workers=2) as executor:
            ctx_fut = executor.submit(self._build_scoped_context, current_user)
            members_fut = executor.submit(self.db.team_members.list_all, page_size=500)
            ctx = ctx_fut.result()
            all_members = members_fut.result()
        members_by_team: dict[str, list[dict[str, Any]]] = {}
        for row in all_members:
            tid = str(row.get("team_id") or "").strip()
            if tid:
                members_by_team.setdefault(tid, []).append(row)

        submitted_statuses = {"submitted", "under_review", "evaluated"}
        scoped: list[dict[str, Any]] = []
        for team in ctx["scoped_teams"]:
            tid = str(team.get("id") or "").strip()
            team_name = str(team.get("team_name") or "")
            college_name = str(team.get("college_name") or "")
            department = str(team.get("department") or "")
            team_members = members_by_team.get(tid, [])
            count = len(team_members)
            proj = ctx["projects_by_team"].get(tid)
            pid = str(proj.get("id") or "") if proj else ""
            sub = ctx["submissions_by_project"].get(pid) if pid else None
            sub_raw = str((sub or {}).get("submission_status") or "").strip().lower()
            is_submitted = bool(proj and sub_raw in submitted_statuses)
            ui_submission_status = "SUBMITTED" if is_submitted else "NOT_SUBMITTED"

            ev = ctx["l1_eval_by_project"].get(pid) if pid else None
            ev_raw = str((ev or {}).get("evaluation_status") or "").strip().lower()
            if not is_submitted:
                ui_level1_status = "NOT_SUBMITTED"
            elif ev:
                ui_level1_status = "FINALIZED" if ev_raw == "finalized" else "DRAFT"
            else:
                ui_level1_status = "PENDING"

            domain_name = (
                str(
                    (ctx["domains_by_id"].get(str(proj.get("domain_id") or "")) or {}).get("name")
                    or ""
                )
                if proj
                else ""
            )
            project_title = str(proj.get("project_title") or "") if proj else ""
            scoped.append(
                {
                    # Evaluator UI contract keys (TeamTable.jsx, Level1Evaluation.jsx, Level2Ranking.jsx)
                    "id": tid,
                    "name": team_name,
                    "college": college_name,
                    "department": department,
                    "registrationCode": str(
                        team.get("registration_code") or f"REG-{tid[:8].upper()}"
                    ),
                    "registeredAt": team.get("created_at"),
                    "submissionStatus": ui_submission_status,
                    "submittedAt": (
                        (sub or {}).get("submitted_at") or proj.get("created_at")
                        if proj
                        else None
                    ),
                    "level1Status": ui_level1_status,
                    "level1TotalMarks": (
                        float(ev["total_score"])
                        if ev and ev_raw == "finalized" and ev.get("total_score") is not None
                        else None
                    ),
                    # Preserved Supabase-adapter keys for backward compatibility
                    "teamId": tid,
                    "teamName": team_name,
                    "collegeName": college_name,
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
                            "id": pid,
                            "hackathonId": str(proj.get("hackathon_id") or ""),
                            "title": project_title,
                            "projectTitle": project_title,
                            "domain": domain_name,
                            "domainId": str(proj.get("domain_id") or "") or None,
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

        if search and search.strip():
            term = search.strip().lower()
            scoped = [
                t
                for t in scoped
                if term in t["id"].lower()
                or term in t["name"].lower()
                or term in str((t.get("project") or {}).get("title") or "").lower()
                or term in str((t.get("project") or {}).get("domain") or "").lower()
            ]
        if domain and domain.strip() and domain.strip().upper() != "ALL":
            dom_term = domain.strip().lower()
            scoped = [
                t
                for t in scoped
                if str((t.get("project") or {}).get("domain") or "").lower() == dom_term
            ]
        if submission_status and submission_status.strip() and submission_status.strip().upper() != "ALL":
            sub_term = submission_status.strip().upper()
            scoped = [t for t in scoped if t["submissionStatus"].upper() == sub_term]
        if evaluation_status and evaluation_status.strip() and evaluation_status.strip().upper() != "ALL":
            eval_term = evaluation_status.strip().upper()
            scoped = [t for t in scoped if t["level1Status"].upper() == eval_term]

        reverse = False
        sort_key = (sort or "id").strip()
        if sort_key.startswith("-"):
            reverse = True
            sort_key = sort_key[1:]

        def _sort_value(item: dict[str, Any]) -> str:
            if sort_key in {"projectTitle", "title"}:
                return str((item.get("project") or {}).get("title") or "")
            if sort_key == "domain":
                return str((item.get("project") or {}).get("domain") or "")
            return str(item.get(sort_key) or "")

        scoped.sort(key=_sort_value, reverse=reverse)
        total = len(scoped)
        start = (page - 1) * page_size
        return {
            "items": scoped[start : start + page_size],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    def get_assigned_project(
        self,
        current_user: dict[str, Any],
        project_id: str,
        *,
        assigned_project_ids: Collection[str] | None,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        if assigned_project_ids is None:
            fail_closed_assignments_unconfigured()
        assert_evaluator_assigned_to_project(
            current_user,
            project_id,
            assigned_project_ids=assigned_project_ids,
        )
        project = self.db.projects.get_by_id(project_id)
        if not project:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
        return project

    def get_team_project_bundle(
        self, current_user: dict[str, Any], team_id: str
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        # Security invariant: assignment check ALWAYS runs before fetching protected data.
        project, assignment = self._require_team_assignment(current_user, team_id)
        pid = str(project["id"])
        domain_id = str(project.get("domain_id") or "")
        with ThreadPoolExecutor(max_workers=6) as executor:
            team_fut = executor.submit(self.db.teams.get_by_id, team_id)
            members_fut = executor.submit(self.db.team_members.list_for_team, team_id)
            sub_fut = executor.submit(self.db.project_submissions.get_by_project, pid)
            docs_fut = executor.submit(self.db.project_documents.list_for_project, pid)
            links_fut = executor.submit(self.db.project_links.list_for_project, pid)
            domain_fut = executor.submit(_get_cached_domain_name, self.db, domain_id)
            team = team_fut.result() or {}
            members = members_fut.result()
            sub = sub_fut.result()
            docs = docs_fut.result()
            links = links_fut.result()
            domain_name = domain_fut.result()
        sub_raw = str((sub or {}).get("submission_status") or "").strip().lower()
        is_submitted = sub_raw in {"submitted", "under_review", "evaluated"}
        return {
            "id": team_id,
            "teamId": team_id,
            "name": str(team.get("team_name") or ""),
            "college": str(team.get("college_name") or ""),
            "collegeName": str(team.get("college_name") or ""),
            "department": str(team.get("department") or ""),
            "registrationCode": str(team.get("registration_code") or ""),
            "registeredAt": team.get("created_at"),
            "submittedAt": (sub or {}).get("submitted_at"),
            "submissionStatus": "SUBMITTED" if is_submitted else "NOT_SUBMITTED",
            "memberCount": len(members),
            "evaluationLevel": str(assignment.get("evaluation_level") or "L1"),
            "assignmentStatus": str(assignment.get("assignment_status") or "assigned"),
            "project": _build_legacy_compat_project_dict(
                project,
                submission=sub,
                documents=docs,
                links=links,
                file_route_prefix="/api/evaluator/files",
                domain_name=domain_name,
            ),
        }

    def get_team_evaluation_bundle(
        self, current_user: dict[str, Any], team_id: str
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        # Security invariant: assignment check ALWAYS runs before fetching protected data.
        _, assignment = self._require_team_assignment(current_user, team_id)
        with ThreadPoolExecutor(max_workers=2) as executor:
            rubric_fut = executor.submit(self.get_active_rubric)
            ev_fut = executor.submit(
                self.db.evaluations.get_by_assignment, str(assignment["id"])
            )
            rubric = rubric_fut.result()
            ev = ev_fut.result()
        if not ev:
            return {
                "teamId": team_id,
                "rubric": rubric,
                "evaluation": None,
                "correctionRequests": [],
            }
        eid = str(ev["id"])
        with ThreadPoolExecutor(max_workers=3) as executor:
            scores_fut = executor.submit(self.db.evaluation_scores.list_for_evaluation, eid)
            comments_fut = executor.submit(self.db.evaluation_comments.list_for_evaluation, eid)
            corr_fut = executor.submit(
                self.db.evaluation_correction_requests.list_for_evaluation, eid
            )
            scores = scores_fut.result()
            comments = comments_fut.result()
            corr_rows = corr_fut.result()
        crit_by_id = {c["criterionId"]: c for c in rubric["criteria"]}
        score_map = {
            (crit_by_id.get(str(s["criterion_id"]), {}).get("id") or str(s["criterion_id"])): float(
                s["score"]
            )
            for s in scores
        }
        return {
            "teamId": team_id,
            "rubric": rubric,
            "evaluation": {
                "id": eid,
                "teamId": team_id,
                "assignmentId": str(assignment["id"]),
                "rubricVersionId": str(ev["rubric_version_id"]),
                "status": str(ev.get("evaluation_status") or "draft").upper(),
                "totalScore": float(ev.get("total_score") or 0),
                "scores": score_map,
                "comments": comments[-1]["comment_text"] if comments else "",
                "finalizedAt": ev.get("finalized_at"),
                "updatedAt": ev.get("updated_at"),
            },
            "correctionRequests": [
                {
                    "id": str(r["id"]),
                    "reason": str(r.get("reason") or ""),
                    "status": str(r.get("status") or ""),
                    "reviewNotes": r.get("review_notes"),
                    "requestedBy": str(r.get("requested_by") or ""),
                    "reviewedBy": r.get("reviewed_by"),
                    "createdAt": r.get("created_at"),
                    "reviewedAt": r.get("reviewed_at"),
                }
                for r in corr_rows
            ],
        }

    def validate_evaluation_write(
        self,
        current_user: dict[str, Any],
        *,
        assigned_evaluator_user_id: str | None,
        current_evaluation_status: str | None,
        target_status: str,
        pending_correction_request: bool = False,
    ) -> str:
        try:
            validated_target = validate_evaluation_status(target_status)
            current_clean = (
                validate_evaluation_status(current_evaluation_status)
                if current_evaluation_status is not None
                else None
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        assert_can_modify_evaluation(
            current_user,
            assigned_evaluator_user_id=assigned_evaluator_user_id,
            evaluation_status=current_clean,
            pending_correction_request=pending_correction_request,
        )
        return validated_target

    def upsert_evaluation(
        self,
        current_user: dict[str, Any],
        team_id: str,
        *,
        scores: dict[str, Any],
        comments: str = "",
        target_status: str = "draft",
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        _, assignment = self._require_team_assignment(current_user, team_id)
        rubric = self.get_active_rubric()
        rv_id = rubric["id"]
        criteria = rubric["criteria"]

        ev = self.db.evaluations.get_by_assignment(str(assignment["id"]))
        pending_corr = (
            self.db.evaluation_correction_requests.get_pending_for_evaluation(str(ev["id"]))
            if ev
            else None
        )
        assigned_eval_row = self.db.evaluators.get_by_id(str(assignment["evaluator_id"]))
        assigned_profile_id = (
            str(assigned_eval_row["profile_id"]) if assigned_eval_row else None
        )

        validated_target = self.validate_evaluation_write(
            current_user,
            assigned_evaluator_user_id=assigned_profile_id,
            current_evaluation_status=str(ev["evaluation_status"]) if ev else None,
            target_status=target_status,
            pending_correction_request=bool(pending_corr),
        )

        # Resolve incoming keys (slug OR DB criterion UUID)
        by_slug = {c["id"]: c for c in criteria}
        by_uuid = {c["criterionId"]: c for c in criteria}
        resolved_scores: list[tuple[dict[str, Any], float]] = []
        for raw_key, raw_val in (scores or {}).items():
            crit = by_uuid.get(str(raw_key)) or by_slug.get(str(raw_key))
            if not crit:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unknown rubric criterion '{raw_key}'.",
                )
            numeric = float(raw_val)
            if numeric < 0 or numeric > crit["maxMarks"]:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Score for '{crit['label']}' must be between 0 and {crit['maxMarks']}.",
                )
            resolved_scores.append((crit, numeric))

        if validated_target == "finalized" and len(resolved_scores) != len(criteria):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Cannot finalize: all {len(criteria)} rubric criteria must be scored "
                    f"(found {len(resolved_scores)})."
                ),
            )

        total_score = round(sum(val for _, val in resolved_scores), 2)
        now = utc_now_iso()

        if not ev:
            ev = self.db.evaluations.create(
                {
                    "assignment_id": str(assignment["id"]),
                    "rubric_version_id": rv_id,
                    "evaluation_status": "draft",
                    "total_score": total_score,
                }
            )
            if not ev:
                raise HTTPException(status_code=500, detail="Failed to create evaluation record.")
        eid = str(ev["id"])
        existing_scores = {
            str(s["criterion_id"]): s for s in self.db.evaluation_scores.list_for_evaluation(eid)
        }
        for crit, numeric in resolved_scores:
            cid = crit["criterionId"]
            if cid in existing_scores:
                self.db.evaluation_scores.update(
                    str(existing_scores[cid]["id"]), {"score": numeric}
                )
            else:
                self.db.evaluation_scores.create(
                    {
                        "evaluation_id": eid,
                        "rubric_version_id": str(ev["rubric_version_id"]),
                        "criterion_id": cid,
                        "max_marks": crit["maxMarks"],
                        "score": numeric,
                    }
                )

        if comments and comments.strip():
            self.db.evaluation_comments.create(
                {"evaluation_id": eid, "comment_text": comments.strip()}
            )

        update_payload: dict[str, Any] = {
            "evaluation_status": validated_target,
            "total_score": total_score,
        }
        if validated_target == "finalized":
            update_payload["finalized_at"] = now
        self.db.evaluations.update(eid, update_payload)

        if validated_target == "finalized":
            self.db.evaluator_assignments.update(
                str(assignment["id"]),
                {"assignment_status": "completed", "completed_at": now},
            )
        elif str(assignment.get("assignment_status")) == "assigned":
            self.db.evaluator_assignments.update(
                str(assignment["id"]), {"assignment_status": "in_progress"}
            )

        self.db.evaluation_history.create(
            {
                "evaluation_id": eid,
                "action": validated_target,
                "previous_data": ev,
                "new_data": {**ev, **update_payload},
            }
        )
        return self.get_team_evaluation_bundle(current_user, team_id)["evaluation"]

    def request_correction(
        self, current_user: dict[str, Any], team_id: str, *, reason: str
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        _, assignment = self._require_team_assignment(current_user, team_id)
        ev = self.db.evaluations.get_by_assignment(str(assignment["id"]))
        if not ev:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No evaluation record exists for this team.",
            )
        eid = str(ev["id"])
        if str(ev.get("evaluation_status")) != "finalized":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only finalized evaluations require a correction request.",
            )
        if self.db.evaluation_correction_requests.get_pending_for_evaluation(eid):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A correction request is already pending admin authorization.",
            )
        cleaned_reason = reason.strip()
        if not cleaned_reason:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Provide a reason for the correction request.",
            )
        created = self.db.evaluation_correction_requests.create(
            {
                "evaluation_id": eid,
                "requested_by": str(current_user["id"]),
                "reason": cleaned_reason,
                "status": "pending",
            }
        )
        return {
            "id": str((created or {}).get("id") or ""),
            "teamId": team_id,
            "evaluationId": eid,
            "reason": cleaned_reason,
            "status": "pending",
            "requestedBy": str(current_user["id"]),
        }

    def find_authorized_project_for_file(
        self,
        current_user: dict[str, Any],
        file_id: str,
        *,
        team_id: str | None = None,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        assignments = self._get_scoped_assignments(current_user)
        assigned_pids = {str(a.get("project_id") or "") for a in assignments}
        projects = (
            [p for p in [self.db.projects.get_by_team(team_id)] if p]
            if team_id
            else self.db.projects.list_all()
        )
        matches = []
        for proj in projects:
            pid = str(proj["id"])
            sub = self.db.project_submissions.get_by_project(pid)
            docs = self.db.project_documents.list_for_project(pid)
            links = self.db.project_links.list_for_project(pid)
            if _submission_or_assets_match_file(
                file_id, submission=sub, documents=docs, links=links
            ):
                matches.append((proj, sub))

        if not matches:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Requested file ID does not belong to any registered project.",
            )

        for proj, sub in matches:
            pid = str(proj["id"])
            if is_admin(current_user) or pid in assigned_pids:
                return {
                    "id": pid,
                    "team_id": str(proj["team_id"]),
                    "drive_file_id": (sub or {}).get("video_file_id"),
                    "demo_video_url": (sub or {}).get("video_url"),
                }

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to access this project's files.",
        )

    def get_rankings(
        self,
        current_user: dict[str, Any],
        *,
        hackathon_id: str | None = None,
        required_threshold: int = 0,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        rows = self._serialize_ranking_rows(ctx)
        audit_history = self._serialize_ranking_audit(ctx)
        if hackathon_id:
            hid = str(hackathon_id)
            matching_pids = {
                str(r.get("project_id") or "")
                for r in ctx["scoped_rankings"]
                if str(r.get("hackathon_id") or "") == hid
            }
            rows = [row for row in rows if row.get("projectId") in matching_pids]
            audit_history = [
                entry for entry in audit_history if entry.get("projectId") in matching_pids
            ]

        # Detect any assigned projects whose L1 evaluation is finalized but not yet
        # represented in `public.rankings` (e.g., finalized after an earlier submission).
        ranked_pids = {str(row.get("projectId") or "") for row in rows}
        newly_eligible: list[dict[str, Any]] = []
        for pid in sorted(ctx.get("finalized_pids") or set()):
            if pid in ranked_pids:
                continue
            proj = ctx["projects_by_id"].get(pid) or {}
            if hackathon_id and str(proj.get("hackathon_id") or "") != str(hackathon_id):
                continue
            tid = str(proj.get("team_id") or "")
            team = ctx["teams_by_id"].get(tid) or {}
            dom = ctx["domains_by_id"].get(str(proj.get("domain_id") or "")) or {}
            ev = ctx["l1_eval_by_project"].get(pid) or {}
            sub = ctx["submissions_by_project"].get(pid) or {}
            raw_total = ev.get("total_score")
            total_score = float(raw_total) if raw_total is not None else 0.0
            entry = {
                "id": f"eligible-{pid}",
                "rankingId": None,
                "hackathonId": str(proj.get("hackathon_id") or ""),
                "teamId": tid,
                "teamName": str(team.get("team_name") or ""),
                "projectId": pid,
                "projectTitle": str(proj.get("project_title") or ""),
                "domain": str(dom.get("name") or "—"),
                "level1TotalMarks": total_score,
                "totalScore": total_score,
                "score15Marks": None,
                "score10Marks": None,
                "presentationScore": None,
                "submittedAt": sub.get("submitted_at"),
                "provisionalRank": None,
                "rankPosition": None,
                "finalRank": None,
                "dbFinalRank": None,
                "submittedToAdmin": False,
                "manualAdjustmentReason": None,
                "manualAdjustment": None,
                "rankingStatus": "ELIGIBLE_PENDING_RANKING",
                "pendingInclusion": True,
            }
            newly_eligible.append(entry)

        all_rows = rows + newly_eligible
        if newly_eligible:
            self._attach_tie_break_display_scores(ctx, newly_eligible)

        actor_name = str(
            current_user.get("full_name") or current_user.get("email") or "Evaluator"
        )
        submission = self._serialize_ranking_submission(ctx, actor_name=actor_name)
        return {
            "stage": ctx["stage"],
            "tieBreakRules": list(SUPABASE_TIE_BREAK_RULES),
            "rows": all_rows,
            "newlyEligibleTeams": newly_eligible,
            "needsRankingRefresh": bool(newly_eligible),
            "eligibleCount": len(all_rows),
            "auditHistory": audit_history,
            "submission": submission,
            "total": len(all_rows),
            "evaluationLevels": list(CONFIRMED_EVALUATION_LEVELS),
            "canPublishOfficialResults": False,
        }

    def _build_scoped_context(
        self,
        current_user: dict[str, Any],
        *,
        required_threshold: int = 0,
        page_size: int = 500,
    ) -> dict[str, Any]:
        """Load and strictly scope evaluator workspace data from Supabase tables."""
        with ThreadPoolExecutor(max_workers=8) as executor:
            assign_fut = executor.submit(self._get_scoped_assignments, current_user)
            projects_fut = executor.submit(self.db.projects.list_all, page_size=page_size)
            teams_fut = executor.submit(self.db.teams.list_all, page_size=page_size)
            subs_fut = executor.submit(self.db.project_submissions.list_all, page_size=page_size)
            domains_fut = executor.submit(_get_cached_domains_list, self.db, page_size)
            profiles_fut = executor.submit(self.db.profiles.list_all, page_size=page_size)
            evaluators_fut = executor.submit(self.db.evaluators.list_all, page_size=page_size)
            hackathons_fut = executor.submit(self.db.hackathons.list_all, page_size=page_size)
            evals_fut = executor.submit(self.db.evaluations.list_all, page_size=page_size)
            corrs_fut = executor.submit(
                self.db.evaluation_correction_requests.list_all, page_size=page_size
            )
            rankings_fut = executor.submit(self.db.rankings.list_all, page_size=page_size)

            assignments = assign_fut.result()
            all_projects = projects_fut.result()
            all_teams = teams_fut.result()
            submissions = subs_fut.result()
            domains = domains_fut.result()
            profiles = profiles_fut.result()
            evaluators = evaluators_fut.result()
            hackathons = hackathons_fut.result()
            evaluations = evals_fut.result()
            correction_requests = corrs_fut.result()
            all_rankings = rankings_fut.result()

        assigned_pids = {str(a.get("project_id") or "") for a in assignments if a.get("project_id")}
        is_admin_user = is_admin(current_user)

        scoped_projects = [
            p
            for p in all_projects
            if is_admin_user or str(p.get("id") or "") in assigned_pids
        ]
        scoped_pids = {str(p["id"]) for p in scoped_projects if p.get("id")}
        scoped_tids = {str(p["team_id"]) for p in scoped_projects if p.get("team_id")}

        scoped_teams = [
            t for t in all_teams if is_admin_user or str(t.get("id") or "") in scoped_tids
        ]
        teams_by_id = {str(t["id"]): t for t in all_teams if t.get("id")}
        projects_by_id = {str(p["id"]): p for p in all_projects if p.get("id")}
        projects_by_team = {str(p["team_id"]): p for p in scoped_projects if p.get("team_id")}

        submissions_by_project = {
            str(s["project_id"]): s for s in submissions if s.get("project_id")
        }
        domains_by_id = {str(d["id"]): d for d in domains if d.get("id")}
        profiles_by_id = {str(p["id"]): p for p in profiles if p.get("id")}
        evaluators_by_id = {str(e["id"]): e for e in evaluators if e.get("id")}

        eval_by_assignment = {
            str(e["assignment_id"]): e for e in evaluations if e.get("assignment_id")
        }
        pending_corr_eval_ids = {
            str(cr.get("evaluation_id") or "")
            for cr in correction_requests
            if str(cr.get("status") or "").strip().lower() == "pending"
        }

        assignments_by_project: dict[str, list[dict[str, Any]]] = {}
        for a in assignments:
            pid = str(a.get("project_id") or "")
            if pid and (is_admin_user or pid in scoped_pids):
                assignments_by_project.setdefault(pid, []).append(a)

        l1_assignment_by_project: dict[str, dict[str, Any]] = {}
        l1_eval_by_project: dict[str, dict[str, Any]] = {}
        for pid, proj_assignments in assignments_by_project.items():
            l1 = next(
                (a for a in proj_assignments if str(a.get("evaluation_level") or "") == "L1"),
                proj_assignments[0] if proj_assignments else None,
            )
            if l1:
                l1_assignment_by_project[pid] = l1
                ev = eval_by_assignment.get(str(l1["id"]))
                if ev:
                    l1_eval_by_project[pid] = ev

        submitted_statuses = {"submitted", "under_review", "evaluated"}
        submitted_pids = {
            str(p["id"])
            for p in scoped_projects
            if (
                submissions_by_project.get(str(p["id"]), {}).get("submission_status") or ""
            ).lower()
            in submitted_statuses
        }
        submitted_count = len(submitted_pids)
        finalized_pids = {
            pid
            for pid, ev in l1_eval_by_project.items()
            if pid in scoped_pids and str(ev.get("evaluation_status") or "").lower() == "finalized"
        }
        finalized_count = len(finalized_pids)
        required = required_threshold if required_threshold > 0 else max(1, submitted_count)
        unlocked = submitted_count >= required and finalized_count >= required

        scoped_rankings = [
            r
            for r in all_rankings
            if is_admin_user or str(r.get("project_id") or "") in scoped_pids
        ]
        rankings_by_project = {
            str(r["project_id"]): r for r in scoped_rankings if r.get("project_id")
        }
        submitted_to_admin = any(bool(r.get("submitted_to_admin")) for r in scoped_rankings)

        active_hackathon = next(
            (h for h in hackathons if str(h.get("status") or "").lower() == "registration_open"),
            hackathons[0] if hackathons else None,
        )
        event_name = str((active_hackathon or {}).get("hackathon_name") or EVENT_NAME)

        stage = {
            "currentStage": "LEVEL_2" if unlocked else "LEVEL_1",
            "currentStageLabel": (
                "Level 2 · Ranking" if unlocked else "Level 1 · Technical Evaluation"
            ),
            "requiredFinalizations": required,
            "finalizedCount": finalized_count,
            "submittedCount": submitted_count,
            "level2Unlocked": unlocked,
            "rankingSubmissionStatus": (
                "SUBMITTED_TO_ADMIN" if submitted_to_admin else "NOT_SUBMITTED"
            ),
            "tieBreakRules": list(SUPABASE_TIE_BREAK_RULES),
            "eventName": event_name,
            "eventSubtitle": EVENT_SUBTITLE,
        }

        return {
            "is_admin": is_admin_user,
            "scoped_pids": scoped_pids,
            "scoped_teams": scoped_teams,
            "teams_by_id": teams_by_id,
            "projects_by_id": projects_by_id,
            "projects_by_team": projects_by_team,
            "submissions_by_project": submissions_by_project,
            "domains_by_id": domains_by_id,
            "profiles_by_id": profiles_by_id,
            "evaluators_by_id": evaluators_by_id,
            "l1_assignment_by_project": l1_assignment_by_project,
            "l1_eval_by_project": l1_eval_by_project,
            "pending_corr_eval_ids": pending_corr_eval_ids,
            "finalized_pids": finalized_pids,
            "scoped_rankings": scoped_rankings,
            "rankings_by_project": rankings_by_project,
            "stage": stage,
            "event_name": event_name,
        }

    def _attach_tie_break_display_scores(
        self, ctx: dict[str, Any], rows: list[dict[str, Any]]
    ) -> None:
        """
        Attach read-only persisted tie-break criterion scores (Tool Integration,
        Reasoning) for display transparency ONLY. Ranking order remains strictly
        owned by Supabase SQL (`public.generate_l1_rankings`).
        """
        if not rows:
            return
        try:
            criteria_rows = (
                self.db.client.table("evaluation_criteria")
                .select("id,criterion_name")
                .execute()
                .data
                or []
            )
            criteria_by_id = {
                str(c["id"]): str(c.get("criterion_name") or "").strip().lower()
                for c in criteria_rows
                if c.get("id")
            }
            score_rows = (
                self.db.client.table("evaluation_scores")
                .select("evaluation_id,criterion_id,score")
                .execute()
                .data
                or []
            )
            tie_scores_by_eval: dict[str, dict[str, float]] = {}
            for s in score_rows:
                eid = str(s.get("evaluation_id") or "")
                cname = criteria_by_id.get(str(s.get("criterion_id") or ""), "")
                if not eid or not cname:
                    continue
                if "tool integration" in cname:
                    tie_scores_by_eval.setdefault(eid, {})["tool"] = float(s.get("score") or 0)
                elif "reasoning" in cname:
                    tie_scores_by_eval.setdefault(eid, {})["reasoning"] = float(s.get("score") or 0)
            for row in rows:
                pid = str(row.get("projectId") or "")
                ev = ctx["l1_eval_by_project"].get(pid) or {}
                ev_id = str(ev.get("id") or "")
                scores = tie_scores_by_eval.get(ev_id, {})
                row["toolIntegrationScore"] = scores.get("tool")
                row["reasoningScore"] = scores.get("reasoning")
        except Exception:
            for row in rows:
                row.setdefault("toolIntegrationScore", None)
                row.setdefault("reasoningScore", None)

    def _serialize_ranking_rows(self, ctx: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for r in ctx["scoped_rankings"]:
            pid = str(r.get("project_id") or "")
            proj = ctx["projects_by_id"].get(pid) or {}
            tid = str(proj.get("team_id") or "")
            team = ctx["teams_by_id"].get(tid) or {}
            domain_name = str(
                (ctx["domains_by_id"].get(str(proj.get("domain_id") or "")) or {}).get("name")
                or "—"
            )
            sub = ctx["submissions_by_project"].get(pid) or {}
            prov_rank = int(r["rank_position"]) if r.get("rank_position") is not None else None
            has_manual = (
                r.get("final_rank") is not None or r.get("manual_adjustment_reason") is not None
            )
            final_rank = int(r["final_rank"]) if r.get("final_rank") is not None else prov_rank
            is_submitted = bool(r.get("submitted_to_admin"))
            r_status = (
                "SUBMITTED_TO_ADMIN"
                if is_submitted
                else "MANUALLY_ADJUSTED"
                if has_manual
                else "PROVISIONAL"
            )
            rows.append(
                {
                    "id": str(r.get("id") or ""),
                    "rankingId": str(r.get("id") or ""),
                    "hackathonId": str(r.get("hackathon_id") or ""),
                    "teamId": tid,
                    "teamName": str(team.get("team_name") or ""),
                    "projectId": pid,
                    "projectTitle": str(proj.get("project_title") or "—"),
                    "domain": domain_name,
                    "level1TotalMarks": float(r.get("total_score") or 0),
                    "totalScore": (
                        float(r["total_score"]) if r.get("total_score") is not None else None
                    ),
                    "score15Marks": float(r.get("score_15_marks") or 0),
                    "score10Marks": float(r.get("score_10_marks") or 0),
                    "presentationScore": float(r.get("presentation_score") or 0),
                    "submittedAt": str(
                        sub.get("submitted_at") or proj.get("created_at") or ""
                    ),
                    "provisionalRank": prov_rank,
                    "rankPosition": prov_rank,
                    "finalRank": final_rank,
                    "dbFinalRank": (
                        int(r["final_rank"]) if r.get("final_rank") is not None else None
                    ),
                    "submittedToAdmin": is_submitted,
                    "manualAdjustmentReason": r.get("manual_adjustment_reason"),
                    "manualAdjustment": (
                        {
                            "teamId": tid,
                            "previousRank": prov_rank,
                            "updatedRank": final_rank,
                            "reason": str(r.get("manual_adjustment_reason") or ""),
                            "timestamp": r.get("updated_at"),
                        }
                        if has_manual
                        else None
                    ),
                    "rankingStatus": r_status,
                }
            )
        rows.sort(
            key=lambda row: (
                row["finalRank"] if row["finalRank"] is not None else 10**9,
                -row["level1TotalMarks"],
                -row["score15Marks"],
                -row["score10Marks"],
                -row["presentationScore"],
                row["submittedAt"],
                row["teamId"],
            )
        )
        self._attach_tie_break_display_scores(ctx, rows)
        return rows

    def _serialize_ranking_audit(
        self,
        ctx: dict[str, Any],
        *,
        project_id_filter: str | None = None,
        page_size: int = 500,
    ) -> list[dict[str, Any]]:
        raw_audit = self.db.ranking_audit_history.list_all(page_size=page_size)
        entries: list[dict[str, Any]] = []
        for entry in raw_audit:
            pid = str(entry.get("project_id") or "")
            if not ctx["is_admin"] and pid not in ctx["scoped_pids"]:
                continue
            if project_id_filter and pid != project_id_filter:
                continue
            proj = ctx["projects_by_id"].get(pid) or {}
            tid = str(proj.get("team_id") or "")
            team = ctx["teams_by_id"].get(tid) or {}
            actor_prof = ctx["profiles_by_id"].get(str(entry.get("actor_id") or "")) or {}
            raw_action = str(entry.get("action") or "").strip().lower()
            ui_action = (
                "MANUAL_RANK_ADJUSTMENT"
                if raw_action == "manual_adjustment"
                else raw_action.upper()
            )
            entries.append(
                {
                    "id": str(entry.get("id") or ""),
                    "action": ui_action,
                    "teamId": tid or None,
                    "teamName": str(team.get("team_name") or "") or None,
                    "projectId": pid or None,
                    "fromRank": entry.get("previous_rank"),
                    "toRank": entry.get("new_rank"),
                    "reason": str(entry.get("reason") or ""),
                    "actor": str(
                        actor_prof.get("full_name") or entry.get("actor_id") or "System"
                    ),
                    "timestamp": entry.get("created_at"),
                }
            )
        entries.sort(key=lambda e: str(e.get("timestamp") or ""), reverse=True)
        return entries

    def _serialize_ranking_submission(
        self, ctx: dict[str, Any], *, actor_name: str
    ) -> dict[str, Any] | None:
        submitted_rows = [
            r for r in ctx["scoped_rankings"] if bool(r.get("submitted_to_admin"))
        ]
        if not submitted_rows:
            return None
        latest = max(submitted_rows, key=lambda r: str(r.get("updated_at") or ""))
        return {
            "status": "SUBMITTED_TO_ADMIN",
            "submittedBy": actor_name,
            "submittedAt": latest.get("updated_at") or latest.get("created_at"),
            "note": str(latest.get("submission_note") or ""),
            "noteAboutPublication": (
                "Submission to Admin only. Official results are published exclusively by Admin."
            ),
        }

    def get_stage_status(
        self, current_user: dict[str, Any], *, required_threshold: int = 0
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        return ctx["stage"]

    def get_dashboard_summary(
        self, current_user: dict[str, Any], *, required_threshold: int = 0
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        stage = ctx["stage"]
        return {
            "totalRegisteredTeams": len(ctx["scoped_teams"]),
            "totalSubmittedProjects": stage["submittedCount"],
            "pendingLevel1Evaluations": max(
                0, stage["submittedCount"] - stage["finalizedCount"]
            ),
            "completedLevel1Evaluations": stage["finalizedCount"],
            "level2Status": {
                "unlocked": stage["level2Unlocked"],
                "label": (
                    "Unlocked · Ready for ranking"
                    if stage["level2Unlocked"]
                    else (
                        f"Locked · {stage['finalizedCount']}/{stage['requiredFinalizations']} "
                        "Level 1 evaluations finalized"
                    )
                ),
                "finalizedCount": stage["finalizedCount"],
                "requiredCount": stage["requiredFinalizations"],
                "submissionStatus": stage["rankingSubmissionStatus"],
            },
            "eventName": ctx["event_name"],
        }

    def get_team_evaluation_detail(
        self,
        current_user: dict[str, Any],
        team_id: str,
        *,
        required_threshold: int = 0,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        project, assignment = self._require_team_assignment(current_user, team_id)
        pid = str(project["id"])
        bundle = self.get_team_evaluation_bundle(current_user, team_id)
        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        team = ctx["teams_by_id"].get(team_id) or {}
        sub = ctx["submissions_by_project"].get(pid)
        docs = self.db.project_documents.list_for_project(pid)
        links = self.db.project_links.list_for_project(pid)
        domain_name = str(
            (ctx["domains_by_id"].get(str(project.get("domain_id") or "")) or {}).get("name")
            or "—"
        )
        members = self.db.team_members.list_for_team(team_id)

        evaluation = bundle["evaluation"]
        if evaluation:
            ev_rec = ctx["evaluators_by_id"].get(str(assignment.get("evaluator_id") or ""))
            ev_prof = ctx["profiles_by_id"].get(str((ev_rec or {}).get("profile_id") or ""))
            evaluation = {
                **evaluation,
                "evaluatorName": str(
                    (ev_prof or {}).get("full_name")
                    or current_user.get("full_name")
                    or "Evaluator"
                ),
                "status": (
                    "CORRECTION_REQUESTED"
                    if evaluation["id"] in ctx["pending_corr_eval_ids"]
                    else evaluation["status"]
                ),
            }

        ranking_rows = self._serialize_ranking_rows(ctx)
        team_ranking = next((row for row in ranking_rows if row["teamId"] == team_id), None)
        team_audit = self._serialize_ranking_audit(ctx, project_id_filter=pid)
        actor_name = str(current_user.get("full_name") or current_user.get("email") or "Evaluator")

        return {
            "team": {
                "id": team_id,
                "teamId": team_id,
                "name": str(team.get("team_name") or ""),
                "teamName": str(team.get("team_name") or ""),
                "collegeName": str(team.get("college_name") or ""),
                "department": str(team.get("department") or ""),
                "memberCount": len(members),
                "domain": domain_name,
                "submissionStatus": str((sub or {}).get("submission_status") or "draft").upper(),
                "evaluationStatus": evaluation["status"] if evaluation else "PENDING",
                "project": _build_legacy_compat_project_dict(
                    project,
                    submission=sub,
                    documents=docs,
                    links=links,
                    file_route_prefix="/api/evaluator/files",
                    domain_name=domain_name if domain_name != "—" else "",
                ),
            },
            "evaluation": evaluation,
            "rubric": bundle["rubric"],
            "ranking": team_ranking,
            "rankingAudit": team_audit,
            "submission": self._serialize_ranking_submission(ctx, actor_name=actor_name),
        }

    def get_ranking_history(
        self, current_user: dict[str, Any], *, team_id: str | None = None
    ) -> list[dict[str, Any]]:
        assert_role(current_user, "evaluator", "admin")
        project_id_filter: str | None = None
        if team_id:
            project, _ = self._require_team_assignment(current_user, team_id)
            project_id_filter = str(project["id"])
        ctx = self._build_scoped_context(current_user)
        return self._serialize_ranking_audit(ctx, project_id_filter=project_id_filter)

    def adjust_ranking(
        self,
        current_user: dict[str, Any],
        team_id: str,
        *,
        updated_rank: int,
        reason: str,
        required_threshold: int = 0,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        project, _ = self._require_team_assignment(current_user, team_id)
        pid = str(project["id"])

        cleaned_reason = str(reason or "").strip()
        if len(cleaned_reason) < 10:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Provide a manual adjustment reason of at least 10 characters.",
            )

        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        stage = ctx["stage"]
        if not stage["level2Unlocked"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Level 2 ranking is locked until Level 1 evaluations are finalized.",
            )
        if stage["rankingSubmissionStatus"] == "SUBMITTED_TO_ADMIN":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rankings have been submitted to Admin and are locked for edits.",
            )

        existing = ctx["rankings_by_project"].get(pid)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "No persisted ranking exists for this team yet. "
                    "Ask an Admin to generate L1 rankings first."
                ),
            )
        if bool(existing.get("submitted_to_admin")):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rankings have been submitted to Admin and are locked for edits.",
            )
        review_status = str(existing.get("admin_review_status") or "").strip().lower()
        if review_status in {"approved", "published"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Rankings are already '{review_status}' and cannot be modified."
                ),
            )

        max_rank = max(1, len(ctx["scoped_rankings"]))
        bounded_rank = max(1, min(int(updated_rank), max_rank))
        previous_rank = (
            int(existing["final_rank"])
            if existing.get("final_rank") is not None
            else int(existing.get("rank_position") or bounded_rank)
        )
        now = utc_now_iso()
        self.db.rankings.apply_manual_adjustment(
            str(existing["id"]),
            final_rank=bounded_rank,
            reason=cleaned_reason,
            updated_at=now,
        )
        self.db.ranking_audit_history.create(
            {
                "ranking_id": str(existing["id"]),
                "project_id": pid,
                "action": "manual_adjustment",
                "actor_id": str(current_user["id"]),
                "previous_rank": previous_rank,
                "new_rank": bounded_rank,
                "reason": cleaned_reason,
            }
        )

        refreshed = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        return {
            "rows": self._serialize_ranking_rows(refreshed),
            "auditHistory": self._serialize_ranking_audit(refreshed),
        }

    def submit_rankings_to_admin(
        self,
        current_user: dict[str, Any],
        *,
        note: str = "",
        required_threshold: int = 0,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        stage = ctx["stage"]
        if not stage["level2Unlocked"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Level 2 ranking is locked until Level 1 evaluations are finalized.",
            )
        if not ctx["scoped_rankings"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="No rankings exist to submit. Generate L1 rankings before submitting.",
            )
        if stage["rankingSubmissionStatus"] == "SUBMITTED_TO_ADMIN":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rankings have already been submitted to Admin.",
            )
        locked_review_statuses = {
            str(r.get("admin_review_status") or "").strip().lower()
            for r in ctx["scoped_rankings"]
        } & {"approved", "published"}
        if locked_review_statuses:
            state_label = "published" if "published" in locked_review_statuses else "approved"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Rankings are already '{state_label}' and cannot be resubmitted."
                ),
            )
        ranked_pids = set(ctx["rankings_by_project"].keys())
        missing_finalized = ctx["finalized_pids"] - ranked_pids
        if missing_finalized:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Rankings are incomplete for finalized L1 evaluations. "
                    "Regenerate L1 rankings before submitting to Admin."
                ),
            )

        now = utc_now_iso()
        cleaned_note = str(note or "").strip()
        audit_reason = cleaned_note or "Ranking sheet submitted to Admin for review."

        for r in ctx["scoped_rankings"]:
            rid = str(r["id"])
            pid = str(r["project_id"])
            effective_rank = (
                int(r["final_rank"])
                if r.get("final_rank") is not None
                else r.get("rank_position")
            )
            self.db.rankings.mark_submitted_to_admin(
                rid,
                submission_note=cleaned_note or None,
                updated_at=now,
            )
            self.db.ranking_audit_history.create(
                {
                    "ranking_id": rid,
                    "project_id": pid,
                    "action": "submitted_to_admin",
                    "actor_id": str(current_user["id"]),
                    "previous_rank": effective_rank,
                    "new_rank": effective_rank,
                    "reason": audit_reason,
                }
            )

        return {
            "status": "SUBMITTED_TO_ADMIN",
            "submittedBy": str(
                current_user.get("full_name") or current_user.get("email") or "Evaluator"
            ),
            "submittedAt": now,
            "note": cleaned_note,
            "noteAboutPublication": (
                "Submission to Admin only. Official results are published exclusively by Admin."
            ),
        }

    def generate_l1_rankings(
        self,
        current_user: dict[str, Any],
        *,
        hackathon_id: str | None = None,
        rpc_client: Any | None = None,
        required_threshold: int = 0,
    ) -> dict[str, Any]:
        """
        Execute the atomic PostgreSQL RPC `public.generate_l1_rankings(target_hackathon_id)`
        using the caller's verified Supabase Auth JWT (`rpc_client`) so PostgreSQL
        enforces `auth.uid()` and Migration 022's `is_admin() OR (is_evaluator() AND assigned)`.
        Returns strictly evaluator-scoped ranking data via `self.get_rankings(...)`.
        """
        assert_role(current_user, "evaluator", "admin")
        if rpc_client is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Please sign in again to generate rankings.",
            )

        target_hackathon_id = str(hackathon_id or "").strip()
        if not target_hackathon_id:
            hackathons = self.db.hackathons.list_all(page_size=50)
            active = next(
                (
                    h
                    for h in hackathons
                    if str(h.get("status") or "").lower() == "registration_open"
                ),
                hackathons[0] if hackathons else None,
            )
            target_hackathon_id = str((active or {}).get("id") or "").strip()
        if not target_hackathon_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active hackathon found for ranking generation.",
            )

        ctx = self._build_scoped_context(
            current_user, required_threshold=required_threshold
        )
        if not ctx["is_admin"]:
            scoped_assignments = self._get_scoped_assignments(current_user)
            has_l1_hackathon_assignment = any(
                str(a.get("evaluation_level") or "") == "L1"
                and str(
                    (
                        ctx["projects_by_id"].get(str(a.get("project_id") or ""))
                        or {}
                    ).get("hackathon_id")
                    or ""
                )
                == target_hackathon_id
                for a in scoped_assignments
            )
            if not has_l1_hackathon_assignment:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only evaluators assigned to Level 1 evaluations for this hackathon can generate or revise rankings.",
                )
        if not ctx["stage"]["level2Unlocked"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Level 2 ranking is locked until Level 1 evaluations are finalized.",
            )

        hackathon_rankings = [
            r
            for r in ctx["scoped_rankings"]
            if str(r.get("hackathon_id") or "") == target_hackathon_id
            or str(
                (
                    ctx["projects_by_id"].get(str(r.get("project_id") or "")) or {}
                ).get("hackathon_id")
                or ""
            )
            == target_hackathon_id
        ]
        if any(
            str(r.get("admin_review_status") or "").strip().lower() == "published"
            for r in hackathon_rankings
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Official rankings for this hackathon have already been published and cannot be regenerated.",
            )

        has_submitted = any(bool(r.get("submitted_to_admin")) for r in hackathon_rankings)
        ranked_pids = {
            str(r.get("project_id") or "")
            for r in hackathon_rankings
            if r.get("project_id")
        }
        has_newly_eligible = any(
            str(
                (ctx["projects_by_id"].get(pid) or {}).get("hackathon_id") or ""
            )
            == target_hackathon_id
            and str(
                (ctx["l1_assignment_by_project"].get(pid) or {}).get(
                    "evaluation_level"
                )
                or ""
            )
            == "L1"
            and pid not in ranked_pids
            for pid in ctx["finalized_pids"]
        )
        if has_submitted and not has_newly_eligible:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rankings have already been submitted to Admin and no newly finalized L1 projects are pending inclusion.",
            )

        try:
            rpc_client.rpc(
                "generate_l1_rankings",
                {"target_hackathon_id": target_hackathon_id},
            ).execute()
        except HTTPException:
            raise
        except Exception as exc:
            err_code = str(getattr(exc, "code", "") or "")
            err_msg = str(getattr(exc, "message", "") or "")
            if not err_msg and exc.args and isinstance(exc.args[0], dict):
                err_code = str(exc.args[0].get("code") or err_code)
                err_msg = str(exc.args[0].get("message") or "")
            if not err_msg:
                err_msg = str(exc)

            lower = err_msg.lower()
            if (
                "only admins" in lower
                or "only admins or evaluators" in lower
                or "only non-admin evaluators" in lower
                or err_code == "42501"
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only assigned L1 evaluators can generate or revise rankings.",
                ) from exc
            if "hackathon not found" in lower:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Hackathon not found.",
                ) from exc
            if (
                err_code in {"23514", "21000"}
                or "submitted to admin" in lower
                or "submitted, approved, or published" in lower
                or "already been published" in lower
                or "no newly finalized l1 projects" in lower
                or "missing required rubric" in lower
                or "duplicate score" in lower
                or "do not match the evaluation rubric" in lower
                or "manually adjusted" in lower
                or "multiple finalized l1 evaluations" in lower
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=err_msg or "Ranking generation blocked by protection rules.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not generate rankings right now. Please try again later.",
            ) from exc

        return self.get_rankings(
            current_user,
            hackathon_id=target_hackathon_id,
            required_threshold=required_threshold,
        )

    def get_evaluation_history(
        self,
        current_user: dict[str, Any],
        *,
        search: str | None = None,
        domain: str | None = None,
        evaluation_status: str | None = None,
        ranking_status: str | None = None,
    ) -> dict[str, Any]:
        assert_role(current_user, "evaluator", "admin")
        ctx = self._build_scoped_context(current_user)
        ranking_rows = self._serialize_ranking_rows(ctx)
        ranking_by_team = {row["teamId"]: row for row in ranking_rows}

        items: list[dict[str, Any]] = []
        for team in ctx["scoped_teams"]:
            tid = str(team["id"])
            proj = ctx["projects_by_team"].get(tid)
            if not proj:
                continue
            pid = str(proj["id"])
            ev = ctx["l1_eval_by_project"].get(pid)
            ranking = ranking_by_team.get(tid)
            domain_name = str(
                (ctx["domains_by_id"].get(str(proj.get("domain_id") or "")) or {}).get("name")
                or "—"
            )
            if ev:
                ev_id = str(ev["id"])
                ev_raw_status = str(ev.get("evaluation_status") or "").lower()
                if ev_id in ctx["pending_corr_eval_ids"]:
                    ev_ui_status = "CORRECTION_REQUESTED"
                elif ev_raw_status == "finalized":
                    ev_ui_status = "FINALIZED"
                else:
                    ev_ui_status = "DRAFT"
            else:
                ev_raw_status = ""
                ev_ui_status = "PENDING"

            items.append(
                {
                    "teamId": tid,
                    "teamName": str(team.get("team_name") or ""),
                    "department": str(team.get("department") or ""),
                    "projectTitle": str(proj.get("project_title") or "—"),
                    "domain": domain_name,
                    "level1Marks": (
                        float(ev["total_score"])
                        if ev and ev_raw_status == "finalized" and ev.get("total_score") is not None
                        else None
                    ),
                    "evaluationStatus": ev_ui_status,
                    "evaluationDate": (
                        ev.get("finalized_at") or ev.get("updated_at") if ev else None
                    ),
                    "rankingStatus": ranking["rankingStatus"] if ranking else "NOT_ELIGIBLE",
                    "finalRank": ranking["finalRank"] if ranking else None,
                }
            )

        if search and search.strip():
            term = search.strip().lower()
            items = [
                item
                for item in items
                if term in item["teamId"].lower()
                or term in item["teamName"].lower()
                or term in item["projectTitle"].lower()
            ]
        if domain and domain != "ALL":
            items = [item for item in items if item["domain"].lower() == domain.lower()]
        if evaluation_status and evaluation_status != "ALL":
            items = [
                item
                for item in items
                if item["evaluationStatus"].upper() == evaluation_status.upper()
            ]
        if ranking_status and ranking_status != "ALL":
            items = [
                item
                for item in items
                if item["rankingStatus"].upper() == ranking_status.upper()
            ]

        return {"items": items, "total": len(items)}


class AdminSupabaseAdapter:
    """Admin adapter covering confirmed 26-table workflows."""

    def __init__(self, db: TeammateDatabase) -> None:
        self.db = db

    def get_summary(
        self, current_user: dict[str, Any], *, page_size: int = 500
    ) -> dict[str, Any]:
        assert_role(current_user, "admin")
        return self.db.get_confirmed_overview(page_size=page_size)

    def get_dashboard(
        self,
        current_user: dict[str, Any],
        *,
        required_threshold: int = 1,
        page_size: int = 500,
    ) -> dict[str, Any]:
        """
        Aggregate real Supabase data across all 28 tables (`.range()` paginated)
        into the exact response shape expected by `AdminDashboardPage.jsx`.
        """
        assert_role(current_user, "admin")

        with ThreadPoolExecutor(max_workers=8) as executor:
            teams_f = executor.submit(self.db.teams.list_all, page_size=page_size)
            team_members_f = executor.submit(self.db.team_members.list_all, page_size=page_size)
            participants_f = executor.submit(self.db.participants.list_all, page_size=page_size)
            profiles_f = executor.submit(self.db.profiles.list_all, page_size=page_size)
            projects_f = executor.submit(self.db.projects.list_all, page_size=page_size)
            submissions_f = executor.submit(self.db.project_submissions.list_all, page_size=page_size)
            documents_f = executor.submit(self.db.project_documents.list_all, page_size=page_size)
            links_f = executor.submit(self.db.project_links.list_all, page_size=page_size)
            domains_f = executor.submit(_get_cached_domains_list, self.db, page_size)
            hackathons_f = executor.submit(self.db.hackathons.list_all, page_size=page_size)
            evaluators_f = executor.submit(self.db.evaluators.list_all, page_size=page_size)
            assignments_f = executor.submit(self.db.evaluator_assignments.list_all, page_size=page_size)
            evaluations_f = executor.submit(self.db.evaluations.list_all, page_size=page_size)
            corrs_f = executor.submit(
                self.db.evaluation_correction_requests.list_all, page_size=page_size
            )
            rankings_f = executor.submit(self.db.rankings.list_all, page_size=page_size)
            ranking_audit_f = executor.submit(self.db.ranking_audit_history.list_all, page_size=page_size)
            rubric_versions_f = executor.submit(self.db.rubric_versions.list_all, page_size=page_size)
            announcements_f = executor.submit(self.db.announcements.list_all, page_size=page_size)

            teams = teams_f.result()
            team_members = team_members_f.result()
            participants = participants_f.result()
            profiles = profiles_f.result()
            projects = projects_f.result()
            submissions = submissions_f.result()
            documents = documents_f.result()
            links = links_f.result()
            domains = domains_f.result()
            hackathons = hackathons_f.result()
            evaluators = evaluators_f.result()
            assignments = assignments_f.result()
            evaluations = evaluations_f.result()
            correction_requests = corrs_f.result()
            rankings = rankings_f.result()
            ranking_audit_rows = ranking_audit_f.result()
            rubric_versions = rubric_versions_f.result()
            announcements = announcements_f.result()

        profiles_by_id = {str(p["id"]): p for p in profiles if p.get("id")}
        participants_by_id = {str(p["id"]): p for p in participants if p.get("id")}
        domains_by_id = {str(d["id"]): d for d in domains if d.get("id")}
        teams_by_id = {str(t["id"]): t for t in teams if t.get("id")}
        projects_by_team = {str(p["team_id"]): p for p in projects if p.get("team_id")}
        projects_by_id = {str(p["id"]): p for p in projects if p.get("id")}
        submissions_by_project = {
            str(s["project_id"]): s for s in submissions if s.get("project_id")
        }
        assignments_by_id = {str(a["id"]): a for a in assignments if a.get("id")}
        assignments_by_project: dict[str, list[dict[str, Any]]] = {}
        for a in assignments:
            pid = str(a.get("project_id") or "")
            if pid:
                assignments_by_project.setdefault(pid, []).append(a)

        eval_by_assignment = {
            str(e["assignment_id"]): e for e in evaluations if e.get("assignment_id")
        }
        members_by_team: dict[str, list[dict[str, Any]]] = {}
        for m in team_members:
            tid = str(m.get("team_id") or "")
            if tid:
                members_by_team.setdefault(tid, []).append(m)

        docs_by_project: dict[str, list[dict[str, Any]]] = {}
        for d in documents:
            pid = str(d.get("project_id") or "")
            if pid:
                docs_by_project.setdefault(pid, []).append(d)

        links_by_project: dict[str, list[dict[str, Any]]] = {}
        for l in links:
            pid = str(l.get("project_id") or "")
            if pid:
                links_by_project.setdefault(pid, []).append(l)

        pending_corr_by_eval: dict[str, dict[str, Any]] = {}
        latest_corr_status_by_eval: dict[str, str] = {}
        for cr in correction_requests:
            ev_id = str(cr.get("evaluation_id") or "")
            if not ev_id:
                continue
            cr_status = str(cr.get("status") or "").strip().lower()
            latest_corr_status_by_eval[ev_id] = cr_status
            if cr_status == "pending":
                pending_corr_by_eval[ev_id] = cr

        rankings_by_project = {
            str(r["project_id"]): r for r in rankings if r.get("project_id")
        }

        submitted_statuses = {"submitted", "under_review", "evaluated"}
        submitted_project_count = 0
        finalized_l1_count = 0
        l1_eval_by_project: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}

        for proj in projects:
            pid = str(proj.get("id") or "")
            sub = submissions_by_project.get(pid)
            if sub and str(sub.get("submission_status") or "").lower() in submitted_statuses:
                submitted_project_count += 1
            proj_assignments = assignments_by_project.get(pid, [])
            l1_assignment = next(
                (a for a in proj_assignments if str(a.get("evaluation_level") or "") == "L1"),
                None,
            )
            if l1_assignment:
                ev = eval_by_assignment.get(str(l1_assignment["id"]))
                if ev:
                    l1_eval_by_project[pid] = (l1_assignment, ev)
                    if str(ev.get("evaluation_status") or "").lower() == "finalized":
                        finalized_l1_count += 1

        pending_eval_count = max(0, submitted_project_count - finalized_l1_count)
        submitted_rankings_count = sum(1 for r in rankings if bool(r.get("submitted_to_admin")))
        submitted_to_admin = bool(rankings) and submitted_rankings_count > 0
        publication_status = (
            "Submitted for Admin Review"
            if submitted_to_admin
            else "Pending Level 2 Submission"
        )
        level2_unlocked = finalized_l1_count >= max(1, int(required_threshold or 1)) if submitted_project_count > 0 else False

        admin_teams: list[dict[str, Any]] = []
        for team in teams:
            tid = str(team["id"])
            proj = projects_by_team.get(tid)
            pid = str(proj["id"]) if proj else ""
            sub = submissions_by_project.get(pid) if pid else None
            t_members = members_by_team.get(tid, [])
            leader_name = ""
            leader_phone = ""
            non_leader_members: list[dict[str, str]] = []
            for m in t_members:
                part = participants_by_id.get(str(m.get("participant_id") or ""))
                prof = profiles_by_id.get(str((part or {}).get("profile_id") or ""))
                full_name = str((prof or {}).get("full_name") or "")
                phone = str((part or {}).get("phone") or "")
                if str(m.get("member_role") or "").lower() == "leader":
                    leader_name = full_name
                    leader_phone = phone
                else:
                    non_leader_members.append({"name": full_name, "email": "", "phone": phone})

            domain_name = ""
            normalized_project: dict[str, Any] | None = None
            if proj:
                domain_row = domains_by_id.get(str(proj.get("domain_id") or ""))
                domain_name = str((domain_row or {}).get("name") or "")
                normalized_project = _build_legacy_compat_project_dict(
                    proj,
                    submission=sub,
                    documents=docs_by_project.get(pid, []),
                    links=links_by_project.get(pid, []),
                    file_route_prefix="/api/evaluator/files",
                    domain_name=domain_name,
                )

            l1_pair = l1_eval_by_project.get(pid) if pid else None
            if l1_pair:
                _, l1_ev = l1_pair
                ev_id = str(l1_ev["id"])
                if ev_id in pending_corr_by_eval:
                    level1_status = "CORRECTION_REQUESTED"
                elif str(l1_ev.get("evaluation_status") or "").lower() == "finalized":
                    level1_status = "FINALIZED"
                else:
                    level1_status = "DRAFT"
            else:
                level1_status = "PENDING"

            ranking_row = rankings_by_project.get(pid) if pid else None
            if ranking_row:
                if bool(ranking_row.get("submitted_to_admin")):
                    level2_status = "SUBMITTED_TO_ADMIN"
                elif (
                    ranking_row.get("final_rank") is not None
                    or ranking_row.get("manual_adjustment_reason") is not None
                ):
                    level2_status = "MANUALLY_ADJUSTED"
                else:
                    level2_status = "PROVISIONAL"
            else:
                level2_status = "PENDING"

            sub_status_raw = str((sub or {}).get("submission_status") or "").lower()
            submission_status = (
                "Evaluated"
                if sub_status_raw == "evaluated"
                else "Under Review"
                if sub_status_raw == "under_review"
                else "Submitted"
                if sub_status_raw == "submitted"
                else "Draft"
                if proj
                else "Pending"
            )

            admin_teams.append(
                {
                    "teamId": tid,
                    "teamName": str(team.get("team_name") or ""),
                    "teamSize": str(len(t_members)),
                    "collegeName": str(team.get("college_name") or ""),
                    "department": str(team.get("department") or ""),
                    "leaderName": leader_name,
                    "leaderEmail": "",
                    "leaderPhone": leader_phone,
                    "registrationStatus": "Registered",
                    "submissionStatus": submission_status,
                    "level1Status": level1_status,
                    "level2Status": level2_status,
                    "members": non_leader_members,
                    "project": normalized_project,
                }
            )

        serialized_evaluations: list[dict[str, Any]] = []
        for ev in evaluations:
            ev_id = str(ev.get("id") or "")
            assign = assignments_by_id.get(str(ev.get("assignment_id") or ""))
            proj = projects_by_id.get(str((assign or {}).get("project_id") or ""))
            tid = str((proj or {}).get("team_id") or "")
            ev_status = str(ev.get("evaluation_status") or "").lower()
            serialized_evaluations.append(
                {
                    "id": ev_id,
                    "team_id": tid,
                    "teamId": tid,
                    "projectId": str((proj or {}).get("id") or ""),
                    "evaluator_id": str((assign or {}).get("evaluator_id") or ""),
                    "evaluatorId": str((assign or {}).get("evaluator_id") or ""),
                    "evaluationLevel": str((assign or {}).get("evaluation_level") or ""),
                    "status": ev_status,
                    "evaluation_status": ev_status,
                    "correctionRequestStatus": latest_corr_status_by_eval.get(ev_id),
                    "total_score": ev.get("total_score"),
                    "totalScore": ev.get("total_score"),
                    "finalized_at": ev.get("finalized_at"),
                    "updated_at": ev.get("updated_at"),
                }
            )

        eval_by_id = {str(e["id"]): e for e in evaluations if e.get("id")}
        pending_correction_items: list[dict[str, Any]] = []
        for cr in correction_requests:
            if str(cr.get("status") or "").strip().lower() != "pending":
                continue
            ev_id = str(cr.get("evaluation_id") or "")
            ev = eval_by_id.get(ev_id)
            assign = assignments_by_id.get(str((ev or {}).get("assignment_id") or ""))
            proj = projects_by_id.get(str((assign or {}).get("project_id") or ""))
            tid = str((proj or {}).get("team_id") or "")
            team_row = teams_by_id.get(tid)
            domain_row = domains_by_id.get(str((proj or {}).get("domain_id") or ""))
            pending_correction_items.append(
                {
                    "id": str(cr.get("id") or ""),
                    "evaluationId": ev_id,
                    "teamId": tid,
                    "teamName": str((team_row or {}).get("team_name") or tid),
                    "domain": str((domain_row or {}).get("name") or ""),
                    "reason": str(cr.get("reason") or ""),
                    "status": "pending",
                    "totalScore": (ev or {}).get("total_score"),
                    "evaluatorId": str((assign or {}).get("evaluator_id") or ""),
                    "requestedBy": str(cr.get("requested_by") or ""),
                    "createdAt": cr.get("created_at"),
                    "updatedAt": cr.get("reviewed_at") or cr.get("created_at"),
                }
            )

        computed_rankings: list[dict[str, Any]] = []
        for r in rankings:
            pid = str(r.get("project_id") or "")
            proj = projects_by_id.get(pid)
            tid = str((proj or {}).get("team_id") or "")
            team_row = teams_by_id.get(tid)
            domain_row = domains_by_id.get(str((proj or {}).get("domain_id") or ""))
            prov_rank = r.get("rank_position")
            final_rank = r.get("final_rank") if r.get("final_rank") is not None else prov_rank
            manual_reason = r.get("manual_adjustment_reason")
            is_submitted = bool(r.get("submitted_to_admin"))
            r_status = (
                "SUBMITTED_TO_ADMIN"
                if is_submitted
                else "MANUALLY_ADJUSTED"
                if (r.get("final_rank") is not None or manual_reason is not None)
                else "PROVISIONAL"
            )
            computed_rankings.append(
                {
                    "id": str(r.get("id") or ""),
                    "rankingId": str(r.get("id") or ""),
                    "teamId": tid,
                    "teamName": str((team_row or {}).get("team_name") or ""),
                    "projectId": pid,
                    "projectTitle": str((proj or {}).get("project_title") or ""),
                    "domain": str((domain_row or {}).get("name") or ""),
                    "hackathonId": str(r.get("hackathon_id") or ""),
                    "evaluationId": str(r.get("evaluation_id") or ""),
                    "provisionalRank": prov_rank,
                    "finalRank": final_rank,
                    "level1TotalMarks": r.get("total_score"),
                    "totalScore": r.get("total_score"),
                    "score15Marks": r.get("score_15_marks"),
                    "score10Marks": r.get("score_10_marks"),
                    "presentationScore": r.get("presentation_score"),
                    "manualAdjustment": (
                        {"reason": str(manual_reason), "updatedRank": final_rank}
                        if (r.get("final_rank") is not None or manual_reason is not None)
                        else None
                    ),
                    "submittedToAdmin": is_submitted,
                    "submissionNote": r.get("submission_note"),
                    "rankingStatus": r_status,
                    "updatedAt": r.get("updated_at") or r.get("created_at"),
                }
            )
        computed_rankings.sort(
            key=lambda row: (
                int(row["finalRank"]) if row["finalRank"] is not None else 10**9,
                row["teamName"],
            )
        )

        evaluator_account: dict[str, Any] | None = None
        if evaluators:
            ev_rec = evaluators[0]
            ev_profile_id = str(ev_rec.get("profile_id") or "")
            ev_prof = profiles_by_id.get(ev_profile_id)
            ev_status_raw = str((ev_prof or {}).get("account_status") or "active").lower()
            ev_email = ""
            if ev_profile_id:
                try:
                    auth_resp = self.db.client.auth.admin.get_user_by_id(ev_profile_id)
                    auth_user = getattr(auth_resp, "user", None)
                    if auth_user is None and isinstance(auth_resp, dict):
                        auth_user = auth_resp.get("user")
                    if auth_user is not None:
                        ev_email = str(
                            getattr(auth_user, "email", None)
                            or (auth_user.get("email") if isinstance(auth_user, dict) else "")
                            or ""
                        ).strip()
                except Exception:
                    ev_email = ""
            evaluator_account = {
                "id": str(ev_rec.get("id") or ""),
                "profileId": ev_profile_id,
                "name": str(
                    (ev_prof or {}).get("full_name")
                    or ev_rec.get("designation")
                    or "Evaluator"
                ),
                "email": ev_email,
                "status": "Active" if ev_status_raw == "active" else "Disabled",
                "accountStatus": ev_status_raw,
            }

        l1_progress = {
            "completed": finalized_l1_count,
            "pending": pending_eval_count,
            "total": submitted_project_count,
            "status": (
                "Completed"
                if (submitted_project_count > 0 and finalized_l1_count >= submitted_project_count)
                else "In Progress"
                if (finalized_l1_count > 0 or submitted_project_count > 0)
                else "Pending"
            ),
        }
        l2_progress = {
            "completed": submitted_rankings_count,
            "pending": max(0, len(rankings) - submitted_rankings_count),
            "total": len(rankings),
            "status": (
                "Submitted"
                if submitted_to_admin
                else "In Progress"
                if rankings
                else "Awaiting Submission"
            ),
        }

        recommendations = [
            {
                "teamId": row["teamId"],
                "teamName": row["teamName"],
                "recommendedRank": f"#{row['finalRank']}" if row["finalRank"] is not None else "",
                "rationale": (
                    row["manualAdjustment"]["reason"]
                    if row.get("manualAdjustment") and row["manualAdjustment"].get("reason")
                    else f"Level 1 score: {row['level1TotalMarks']} / 100"
                ),
                "status": row["rankingStatus"],
            }
            for row in computed_rankings
        ]

        history_entries: list[dict[str, Any]] = []
        for h in sorted(
            ranking_audit_rows,
            key=lambda x: str(x.get("created_at") or ""),
            reverse=True,
        ):
            actor_prof = profiles_by_id.get(str(h.get("actor_id") or ""))
            prev_r = h.get("previous_rank")
            new_r = h.get("new_rank")
            detail_text = str(h.get("reason") or "")
            if not detail_text and new_r is not None:
                detail_text = (
                    f"Rank updated from #{prev_r} to #{new_r}"
                    if prev_r is not None
                    else f"Rank set to #{new_r}"
                )
            history_entries.append(
                {
                    "id": str(h.get("id") or ""),
                    "action": str(h.get("action") or "").upper(),
                    "actor": str((actor_prof or {}).get("full_name") or h.get("actor_id") or "System"),
                    "details": detail_text,
                    "createdAt": h.get("created_at"),
                }
            )

        active_hackathon = next(
            (h for h in hackathons if str(h.get("status") or "").lower() == "registration_open"),
            hackathons[0] if hackathons else None,
        )
        selected_rubric = next(
            (r for r in rubric_versions if str(r.get("approval_status") or "").lower() == "approved"),
            rubric_versions[0] if rubric_versions else None,
        )
        rubric_payload: dict[str, Any] | None = None
        if selected_rubric:
            criteria = self.db.evaluation_criteria.list_for_rubric(str(selected_rubric["id"]))
            rubric_payload = {
                "versionNumber": selected_rubric.get("version_number"),
                "name": str(selected_rubric.get("rubric_name") or ""),
                "approvalStatus": str(selected_rubric.get("approval_status") or ""),
                "totalMaxMarks": sum(int(c.get("max_marks") or 0) for c in criteria),
                "criteria": [
                    {
                        "name": str(c.get("criterion_name") or ""),
                        "maxMarks": c.get("max_marks"),
                        "displayOrder": c.get("display_order"),
                    }
                    for c in criteria
                ],
            }

        current_stage_label = (
            "Ranking Submitted to Admin"
            if submitted_to_admin
            else "Level 2 Ranking Unlocked"
            if level2_unlocked
            else "Level 1 Evaluation"
        )

        return {
            "overview": {
                "totalRegisteredTeams": len(teams),
                "projectSubmissions": submitted_project_count,
                "evaluationsCompleted": finalized_l1_count,
                "pendingEvaluations": pending_eval_count,
                "resultsPublicationStatus": publication_status,
            },
            "teams": admin_teams,
            "evaluations": serialized_evaluations,
            "correctionRequests": pending_correction_items,
            "rankings": computed_rankings,
            "evaluator": {
                "account": evaluator_account,
                "level1Progress": l1_progress,
                "level2Progress": l2_progress,
            },
            "ranking": {
                "level1Completion": l1_progress,
                "recommendations": recommendations,
                "publicationStatus": publication_status,
                "history": history_entries,
            },
            "settings": {
                "eventConfiguration": (
                    {
                        "id": str(active_hackathon.get("id") or ""),
                        "hackathonId": str(active_hackathon.get("id") or ""),
                        "eventName": str(active_hackathon.get("hackathon_name") or ""),
                        "status": str(active_hackathon.get("status") or ""),
                        "maxTeamSize": active_hackathon.get("max_team_size", MAX_TEAM_SIZE),
                        "registrationStart": active_hackathon.get("registration_start"),
                        "registrationEnd": active_hackathon.get("registration_end"),
                        "updatedAt": active_hackathon.get("updated_at"),
                        "currentStage": current_stage_label,
                        "level1RequiredFinalizations": max(1, int(required_threshold or 1)),
                    }
                    if active_hackathon
                    else None
                ),
                "domains": [
                    {
                        "name": str(d.get("name") or ""),
                        "status": "Active" if d.get("is_active") is not False else "Inactive",
                    }
                    for d in domains
                ],
                "rubric": rubric_payload,
                "announcements": [
                    {
                        "title": str(a.get("title") or ""),
                        "message": str(a.get("message") or ""),
                        "status": str(a.get("announcement_status") or ""),
                        "createdAt": a.get("published_at") or a.get("created_at"),
                    }
                    for a in announcements
                ],
            },
            "permissions": {
                "canManageEvaluatorAccess": True,
                "canApprovePublication": True,
                "canRejectPublication": True,
                "canPublishResults": False,
                "canManageSettings": True,
            },
        }

    def _serialize_hackathon_registration_control(
        self, row: dict[str, Any]
    ) -> dict[str, Any]:
        hid = str(row.get("id") or "")
        return {
            "id": hid,
            "hackathonId": hid,
            "hackathonName": str(row.get("hackathon_name") or ""),
            "status": str(row.get("status") or ""),
            "registrationStart": row.get("registration_start"),
            "registrationEnd": row.get("registration_end"),
            "maxTeamSize": row.get("max_team_size", MAX_TEAM_SIZE),
            "updatedAt": row.get("updated_at"),
        }

    def get_hackathon_registration_status(
        self, current_user: dict[str, Any], hackathon_id: str
    ) -> dict[str, Any]:
        assert_role(current_user, "admin")
        row = self.db.hackathons.get_by_id(hackathon_id)
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Hackathon not found.",
            )
        return self._serialize_hackathon_registration_control(row)

    def update_hackathon_registration_status(
        self,
        current_user: dict[str, Any],
        hackathon_id: str,
        *,
        new_status: str,
    ) -> dict[str, Any]:
        """
        Admin-only update of a hackathon's registration status (`draft`,
        `registration_open`, or `registration_closed`). Updates only `status`
        and `updated_at`, preserving all other hackathon configuration and
        never modifying teams, participants, projects, submissions, or evaluations.
        """
        assert_role(current_user, "admin")
        normalized_status = str(new_status or "").strip().lower()
        if normalized_status not in ALLOWED_ADMIN_REGISTRATION_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Invalid registration status. Allowed values: "
                    + ", ".join(ALLOWED_ADMIN_REGISTRATION_STATUSES)
                    + "."
                ),
            )
        existing = self.db.hackathons.get_by_id(hackathon_id)
        if not existing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Hackathon not found.",
            )
        now = utc_now_iso()
        updated = self.db.hackathons.update_registration_status(
            hackathon_id,
            status=normalized_status,
            updated_at=now,
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to update hackathon registration status.",
            )
        label_map = {
            "draft": "set to draft",
            "registration_open": "opened",
            "registration_closed": "closed",
        }
        return {
            "message": f"Hackathon registration {label_map[normalized_status]} successfully.",
            **self._serialize_hackathon_registration_control(updated),
        }

    def update_evaluator_access(
        self,
        current_user: dict[str, Any],
        evaluator_id: str,
        *,
        account_status: str,
    ) -> dict[str, Any]:
        """
        Admin-only update of an evaluator's `profiles.account_status` (`active`
        or `disabled`). Uses existing schema only and preserves all
        `evaluator_assignments` and `evaluations` records.
        """
        assert_role(current_user, "admin")
        normalized_status = str(account_status or "").strip().lower()
        if normalized_status not in ("active", "disabled"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid evaluator access status. Allowed values: active, disabled.",
            )
        ev_res = (
            self.db.client.table("evaluators")
            .select("id,profile_id,designation,organization")
            .eq("id", evaluator_id)
            .limit(1)
            .execute()
        )
        ev_rows = ev_res.data or []
        if not ev_rows:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evaluator account not found.",
            )
        ev_row = ev_rows[0]
        profile_id = str(ev_row.get("profile_id") or "")
        if not profile_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Evaluator record is missing a linked profile.",
            )
        now = utc_now_iso()
        prof_res = (
            self.db.client.table("profiles")
            .update({"account_status": normalized_status, "updated_at": now})
            .eq("id", profile_id)
            .execute()
        )
        prof_rows = prof_res.data or []
        if not prof_rows:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Evaluator profile not found.",
            )
        updated_prof = prof_rows[0]
        ev_email = ""
        try:
            auth_resp = self.db.client.auth.admin.get_user_by_id(profile_id)
            auth_user = getattr(auth_resp, "user", None)
            if auth_user is None and isinstance(auth_resp, dict):
                auth_user = auth_resp.get("user")
            if auth_user is not None:
                ev_email = str(
                    getattr(auth_user, "email", None)
                    or (auth_user.get("email") if isinstance(auth_user, dict) else "")
                    or ""
                ).strip()
        except Exception:
            ev_email = ""
        return {
            "id": str(ev_row.get("id") or evaluator_id),
            "profileId": profile_id,
            "name": str(
                updated_prof.get("full_name")
                or ev_row.get("designation")
                or "Evaluator"
            ),
            "email": ev_email,
            "accountStatus": normalized_status,
            "status": "Active" if normalized_status == "active" else "Disabled",
            "updatedAt": updated_prof.get("updated_at") or now,
            "message": (
                "Evaluator access enabled."
                if normalized_status == "active"
                else "Evaluator access disabled."
            ),
        }

    def list_teams_overview(
        self, current_user: dict[str, Any], *, page_size: int = 500
    ) -> dict[str, Any]:
        assert_role(current_user, "admin")
        items = self.db.list_teams_with_member_counts(page_size=page_size)
        return {
            "items": items,
            "total": len(items),
            "maxTeamSize": MAX_TEAM_SIZE,
            "teamsExceedingMaxSizeCount": sum(
                1 for item in items if item["exceedsMaxTeamSize"]
            ),
        }

    def list_rankings_overview(
        self,
        current_user: dict[str, Any],
        *,
        hackathon_id: str | None = None,
        page_size: int = 500,
    ) -> dict[str, Any]:
        assert_role(current_user, "admin")
        items = self.db.list_rankings_with_projects(
            hackathon_id=hackathon_id, page_size=page_size
        )
        return {
            "items": items,
            "total": len(items),
            "evaluationLevels": list(CONFIRMED_EVALUATION_LEVELS),
        }

    def validate_correction_decision(
        self,
        current_user: dict[str, Any],
        *,
        correction_status: str,
        evaluation_status: str,
        decision: str,
    ) -> dict[str, str]:
        assert_role(current_user, "admin")
        try:
            cur_corr = validate_correction_request_status(correction_status)
            cur_eval = validate_evaluation_status(evaluation_status)
            next_corr = validate_correction_request_status(decision)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
            ) from exc

        if cur_corr != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Correction request is already '{cur_corr}' and cannot be decided again.",
            )
        if next_corr not in {"approved", "rejected"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Admin decision must be 'approved' or 'rejected'.",
            )
        if cur_eval != "finalized":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Correction approvals apply only to finalized evaluations.",
            )

        return {
            "nextCorrectionStatus": next_corr,
            "nextEvaluationStatus": "draft" if next_corr == "approved" else "finalized",
            "allowedCorrectionStatuses": ",".join(CONFIRMED_CORRECTION_REQUEST_STATUSES),
            "allowedEvaluationStatuses": ",".join(CONFIRMED_EVALUATION_STATUSES),
        }

    def decide_correction_request(
        self,
        current_user: dict[str, Any],
        team_id: str,
        *,
        approved: bool,
        note: str = "",
    ) -> dict[str, Any]:
        """
        Approve or reject a team's pending correction request and (on approval)
        reopen `evaluations.evaluation_status` from `finalized` -> `draft` while
        preserving scores and evaluator assignment attribution, logging `'reopened'`
        in `evaluation_correction_history`.
        """
        assert_role(current_user, "admin")
        project = self.db.projects.get_by_team(team_id)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found for this team.",
            )
        assignments = self.db.evaluator_assignments.list_for_project(str(project["id"]))
        l1 = None
        ev = None
        pending = None
        ordered_assignments = sorted(
            assignments,
            key=lambda a: 0 if str(a.get("evaluation_level") or "") == "L1" else 1,
        )
        for candidate in ordered_assignments:
            candidate_ev = self.db.evaluations.get_by_assignment(str(candidate["id"]))
            if candidate_ev:
                candidate_pending = (
                    self.db.evaluation_correction_requests.get_pending_for_evaluation(
                        str(candidate_ev["id"])
                    )
                )
                if candidate_pending:
                    l1 = candidate
                    ev = candidate_ev
                    pending = candidate_pending
                    break
        if not l1 and ordered_assignments:
            l1 = ordered_assignments[0]
            ev = self.db.evaluations.get_by_assignment(str(l1["id"]))
        if not l1:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No evaluator assignment exists for this team.",
            )
        if not ev:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No evaluation record exists for this team.",
            )
        if not pending:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This evaluation does not have a pending correction request.",
            )

        decision = "approved" if approved else "rejected"
        transition = self.validate_correction_decision(
            current_user,
            correction_status=str(pending["status"]),
            evaluation_status=str(ev["evaluation_status"]),
            decision=decision,
        )
        now = utc_now_iso()
        self.db.evaluation_correction_requests.update(
            str(pending["id"]),
            {
                "status": transition["nextCorrectionStatus"],
                "reviewed_by": str(current_user["id"]),
                "review_notes": note.strip() or None,
                "reviewed_at": now,
            },
        )
        if approved:
            self.db.evaluations.update(
                str(ev["id"]),
                {"evaluation_status": "draft", "finalized_at": None},
            )
            self.db.evaluator_assignments.update(
                str(l1["id"]),
                {"assignment_status": "in_progress", "completed_at": None},
            )
            self.db.evaluation_correction_history.create(
                {
                    "correction_request_id": str(pending["id"]),
                    "evaluation_id": str(ev["id"]),
                    "action": "reopened",
                    "performed_by": str(current_user["id"]),
                    "previous_data": ev,
                    "new_data": {**ev, "evaluation_status": "draft", "finalized_at": None},
                }
            )
        else:
            self.db.evaluation_correction_history.create(
                {
                    "correction_request_id": str(pending["id"]),
                    "evaluation_id": str(ev["id"]),
                    "action": "rejected",
                    "performed_by": str(current_user["id"]),
                    "previous_data": ev,
                    "new_data": {
                        **ev,
                        "correction_request_status": "rejected",
                        "review_notes": note.strip() or None,
                    },
                }
            )
        return {
            "teamId": team_id,
            "correctionRequestId": str(pending["id"]),
            "approved": approved,
            "status": transition["nextEvaluationStatus"].upper(),
            "correctionStatus": transition["nextCorrectionStatus"],
            "evaluatorId": str(l1.get("evaluator_id") or ""),
            "note": note.strip(),
            "updatedAt": now,
        }

    def generate_l1_rankings(
        self,
        current_user: dict[str, Any],
        hackathon_id: str,
        *,
        rpc_client: Any | None = None,
    ) -> dict[str, Any]:
        """
        Execute the atomic PostgreSQL RPC `public.generate_l1_rankings(target_hackathon_id)`
        defined in migration `020_safe_ranking_regeneration.sql`.

        Requires a user-scoped Supabase client (`rpc_client`) authenticated with the
        Admin's verified Supabase Auth JWT so PostgreSQL sees `auth.uid()`, enforces
        `public.is_admin()`, preserves `id` / `final_rank` / `manual_adjustment_reason` /
        `submitted_to_admin` / `submission_note`, writes `'generated'` audit entries,
        and executes atomically in a single DB transaction.
        """
        assert_role(current_user, "admin")
        if rpc_client is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Please sign in again to generate rankings.",
            )

        try:
            rpc_client.rpc(
                "generate_l1_rankings",
                {"target_hackathon_id": hackathon_id},
            ).execute()
        except HTTPException:
            raise
        except Exception as exc:
            err_code = str(getattr(exc, "code", "") or "")
            err_msg = str(getattr(exc, "message", "") or "")
            if not err_msg and exc.args and isinstance(exc.args[0], dict):
                err_code = str(exc.args[0].get("code") or err_code)
                err_msg = str(exc.args[0].get("message") or "")
            if not err_msg:
                err_msg = str(exc)

            lower = err_msg.lower()
            if "only admins" in lower or err_code == "42501":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only admins can generate rankings.",
                ) from exc
            if "hackathon not found" in lower:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Hackathon not found.",
                ) from exc
            if (
                err_code in {"23514", "21000"}
                or "submitted to admin" in lower
                or "submitted, approved, or published" in lower
                or "manually adjusted" in lower
                or "multiple finalized l1 evaluations" in lower
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=err_msg or "Ranking regeneration blocked by protection rules.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not generate rankings right now. Please try again later.",
            ) from exc

        rankings = self.db.list_rankings_with_projects(hackathon_id=hackathon_id)
        return {
            "hackathonId": hackathon_id,
            "generatedCount": len(rankings),
            "rankings": rankings,
        }

    def _call_admin_ranking_rpc(
        self,
        current_user: dict[str, Any],
        rpc_name: str,
        params: dict[str, Any],
        *,
        rpc_client: Any | None = None,
    ) -> dict[str, Any]:
        assert_role(current_user, "admin")
        if rpc_client is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Please sign in again to complete this ranking action.",
            )
        try:
            res = rpc_client.rpc(rpc_name, params).execute()
        except HTTPException:
            raise
        except Exception as exc:
            err_code = str(getattr(exc, "code", "") or "")
            err_msg = str(getattr(exc, "message", "") or "")
            if not err_msg and exc.args and isinstance(exc.args[0], dict):
                err_code = str(exc.args[0].get("code") or err_code)
                err_msg = str(exc.args[0].get("message") or "")
            if not err_msg:
                err_msg = str(exc)

            lower = err_msg.lower()
            if (
                err_code in {"PGRST202", "42883", "42703"}
                or "could not find the function" in lower
                or ("does not exist" in lower and rpc_name.lower() in lower)
            ):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        "Admin ranking review/publication requires forward migration "
                        "025_admin_ranking_decisions.sql to be reviewed and applied first."
                    ),
                ) from exc
            if "only administrators" in lower or err_code == "42501":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only administrators can perform this ranking action.",
                ) from exc
            if "hackathon not found" in lower:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Hackathon not found.",
                ) from exc
            if "rejection reason is required" in lower:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="A rejection reason is required.",
                ) from exc
            if err_code in {"23514", "21000"} or any(
                phrase in lower
                for phrase in (
                    "already been published",
                    "already been approved",
                    "immutable",
                    "must be submitted",
                    "only submitted rankings",
                    "no rankings exist",
                    "approved by admin before publication",
                )
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=err_msg or "Ranking transition blocked by workflow rules.",
                ) from exc
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not complete the ranking action right now. Please try again later.",
            ) from exc

        data = getattr(res, "data", None)
        if isinstance(data, dict):
            return data
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return data[0]
        return {"status": "ok"}

    def approve_rankings(
        self,
        current_user: dict[str, Any],
        hackathon_id: str,
        *,
        note: str = "",
        rpc_client: Any | None = None,
    ) -> dict[str, Any]:
        return self._call_admin_ranking_rpc(
            current_user,
            "approve_hackathon_rankings",
            {
                "target_hackathon_id": hackathon_id,
                "decision_note": (note or "").strip(),
            },
            rpc_client=rpc_client,
        )

    def reject_rankings(
        self,
        current_user: dict[str, Any],
        hackathon_id: str,
        *,
        reason: str,
        rpc_client: Any | None = None,
    ) -> dict[str, Any]:
        clean_reason = (reason or "").strip()
        if not clean_reason:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="A rejection reason is required.",
            )
        return self._call_admin_ranking_rpc(
            current_user,
            "reject_hackathon_rankings",
            {
                "target_hackathon_id": hackathon_id,
                "rejection_reason": clean_reason,
            },
            rpc_client=rpc_client,
        )

    def publish_rankings(
        self,
        current_user: dict[str, Any],
        hackathon_id: str,
        *,
        note: str = "",
        rpc_client: Any | None = None,
    ) -> dict[str, Any]:
        return self._call_admin_ranking_rpc(
            current_user,
            "publish_hackathon_rankings",
            {
                "target_hackathon_id": hackathon_id,
                "publish_note": (note or "").strip(),
            },
            rpc_client=rpc_client,
        )
