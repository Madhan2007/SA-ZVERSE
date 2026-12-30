from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.core.auth import bearer_scheme, require_roles
from app.core.authorization import (
    assert_role,
    assert_supabase_schema_ready,
    fail_closed_assignments_unconfigured,
    is_admin,
)
from app.core.config import Settings, get_settings
from app.repositories.teammate_schema import TeammateDatabase
from app.services.teammate_adapters import EvaluatorSupabaseAdapter
from app.models.evaluator import (
    AdjustRankPayload,
    CorrectionRequestPayload,
    EvaluationPayload,
    SubmitRankingsPayload,
)
from app.services.drive_service import (
    valid_project_file_id,
    drive_playback_service,
    serve_authorized_project_file,
)
from app.services.evaluation_logic import (
    EVENT_NAME,
    RUBRIC_DEFINITION,
    TIE_BREAK_RULES,
    build_stage_status,
    compute_rankings,
    map_db_eval_status_to_ui,
    project_contains_file,
    serialize_evaluator_team,
    utc_now_iso,
    validate_and_sum_scores,
)
from app.services.supabase_client import (
    get_supabase_client,
    get_user_scoped_supabase_client,
)

router = APIRouter(prefix="/api/evaluator", tags=["Evaluator"])

EVALUATOR_OR_ADMIN = require_roles("evaluator", "admin")


def _guard_evaluator_supabase_mode(
    settings: Settings,
    current_user: dict[str, Any],
    *,
    feature: str,
    unconfirmed_tables: tuple[str, ...],
) -> None:
    """
    In `AUTH_MODE=supabase`, evaluators MUST fail closed until `evaluator_assignments`
    columns are confirmed (never expose unassigned private projects). Admins fail
    closed with explicit missing-table details until schema inspection completes.
    """
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() != "supabase":
        return
    if not is_admin(current_user):
        fail_closed_assignments_unconfigured()
    assert_supabase_schema_ready(
        settings,
        feature=feature,
        unconfirmed_tables=unconfirmed_tables,
    )


def _load_workspace_snapshot() -> dict[str, Any]:
    """Fetch teams, members, projects, evaluations, rankings, and domains from Supabase."""
    supabase = get_supabase_client()
    teams = supabase.table("teams").select("*").order("created_at").execute().data or []
    members = supabase.table("team_members").select("*").execute().data or []
    projects = supabase.table("projects").select("*").execute().data or []
    evaluations = supabase.table("evaluations").select("*").execute().data or []
    rankings = supabase.table("rankings").select("*").execute().data or []
    domains = supabase.table("domains").select("*").execute().data or []

    members_by_team: dict[str, list[dict[str, Any]]] = {}
    for member in members:
        members_by_team.setdefault(str(member["team_id"]), []).append(member)

    return {
        "teams": teams,
        "members_by_team": members_by_team,
        "projects_by_team": {str(p["team_id"]): p for p in projects},
        "evaluations_by_team": {str(e["team_id"]): e for e in evaluations},
        "rankings_by_team": {str(r["team_id"]): r for r in rankings},
        "domains_by_id": {str(d["id"]): d for d in domains},
    }


def _serialize_evaluation_record(
    evaluation: dict[str, Any] | None,
    evaluator_name: str = "Evaluator",
) -> dict[str, Any] | None:
    if not evaluation:
        return None
    db_status = evaluation.get("status", "draft")
    return {
        "id": str(evaluation["id"]),
        "teamId": str(evaluation["team_id"]),
        "scores": evaluation.get("scores") or {},
        "totalScore": float(evaluation.get("total_score") or 0),
        "status": map_db_eval_status_to_ui(db_status),
        "comments": evaluation.get("comments") or "",
        "correctionReason": evaluation.get("correction_reason"),
        "evaluatorId": str(evaluation.get("evaluator_id") or ""),
        "evaluatorName": evaluator_name,
        "createdAt": evaluation.get("updated_at"),
        "updatedAt": evaluation.get("updated_at"),
        "finalizedAt": evaluation.get("updated_at") if db_status == "finalized" else None,
    }


def _build_ranking_audit_history(
    rankings_rows: list[dict[str, Any]],
    rankings_by_team: dict[str, dict[str, Any]],
    actor_name: str,
) -> list[dict[str, Any]]:
    audit: list[dict[str, Any]] = []
    for row in rankings_rows:
        tid = row["teamId"]
        record = rankings_by_team.get(tid)
        if record and record.get("manual_adjustment_reason"):
            audit.append(
                {
                    "id": f"AUD-ADJ-{tid}",
                    "action": "MANUAL_RANK_ADJUSTMENT",
                    "teamId": tid,
                    "teamName": row["teamName"],
                    "fromRank": row["provisionalRank"],
                    "toRank": row["finalRank"],
                    "reason": record["manual_adjustment_reason"],
                    "actor": actor_name,
                    "timestamp": record.get("updated_at") or utc_now_iso(),
                }
            )

    submitted_records = [r for r in rankings_by_team.values() if r.get("submitted_to_admin")]
    if submitted_records:
        latest = max(submitted_records, key=lambda r: str(r.get("updated_at") or ""))
        audit.append(
            {
                "id": "AUD-SUBMIT-ADMIN",
                "action": "SUBMITTED_TO_ADMIN",
                "teamId": None,
                "teamName": None,
                "fromRank": None,
                "toRank": None,
                "reason": latest.get("submission_note")
                or "Ranking sheet submitted to Admin for review.",
                "actor": actor_name,
                "timestamp": latest.get("updated_at") or utc_now_iso(),
            }
        )

    audit.sort(key=lambda entry: str(entry.get("timestamp") or ""), reverse=True)
    return audit


def _resolve_evaluator_name(
    supabase: Any,
    eval_row: dict[str, Any] | None,
    default_name: str = "Evaluator",
) -> str:
    if eval_row and eval_row.get("evaluator_id"):
        user_res = (
            supabase.table("users")
            .select("full_name")
            .eq("id", eval_row["evaluator_id"])
            .limit(1)
            .execute()
        )
        if user_res.data:
            return user_res.data[0].get("full_name") or default_name
    return default_name


def _serialize_ranking_submission(
    rankings_by_team: dict[str, dict[str, Any]],
    actor_name: str,
) -> dict[str, Any] | None:
    submitted_records = [
        r for r in rankings_by_team.values() if r.get("submitted_to_admin")
    ]
    if not submitted_records:
        return None
    latest = max(submitted_records, key=lambda r: str(r.get("updated_at") or ""))
    return {
        "status": "SUBMITTED_TO_ADMIN",
        "submittedBy": actor_name,
        "submittedAt": latest.get("updated_at"),
        "note": latest.get("submission_note") or "",
        "noteAboutPublication": (
            "Submission to Admin only. Official results are published exclusively by Admin."
        ),
    }


@router.post("/logout")
async def logout(
    _current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, bool]:
    """Stateless JWT logout confirmation."""
    return {"success": True}


@router.get("/me")
async def get_me(
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    """Return authenticated evaluator profile and permissions."""
    full_name = current_user.get("full_name") or current_user.get("username") or "Evaluator"
    parts = [p for p in full_name.split() if p]
    initials = "".join(p[0].upper() for p in parts[:2]) or "EV"
    return {
        "id": str(current_user["id"]),
        "name": full_name,
        "email": current_user["email"],
        "username": current_user.get("username") or current_user["email"],
        "role": current_user["role"],
        "designation": "Faculty Evaluator · AI Systems",
        "organization": "SA-ZVERSE-AI Evaluation Panel",
        "initials": initials,
        "accessLevels": ["LEVEL_1", "LEVEL_2"],
        "permissions": {
            "canFinalizeLevel1": True,
            "canAdjustRankings": True,
            "canSubmitRankingsToAdmin": True,
            "canPublishOfficialResults": False,
        },
    }


@router.get("/notifications")
async def get_notifications(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> list[dict[str, Any]]:
    """Return live evaluator notifications derived from current stage progress."""
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(TeammateDatabase(get_supabase_client())).get_notifications(
            current_user
        )
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Evaluator notifications",
        unconfirmed_tables=("evaluator_assignments", "notifications"),
    )
    snap = _load_workspace_snapshot()
    stage = build_stage_status(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        required_threshold=settings.level1_required_finalizations,
    )
    pending = max(0, stage["submittedCount"] - stage["finalizedCount"])
    now = utc_now_iso()
    notes: list[dict[str, Any]] = [
        {
            "id": "N-L1-PROGRESS",
            "title": f"{pending} project(s) awaiting Level 1 finalization",
            "detail": (
                f"{stage['finalizedCount']} of {stage['requiredFinalizations']} required "
                "evaluations are finalized."
            ),
            "timestamp": now,
            "tone": "info" if pending > 0 else "success",
        },
        {
            "id": "N-L2-GATE",
            "title": (
                "Level 2 ranking unlocked"
                if stage["level2Unlocked"]
                else "Level 2 ranking is currently locked"
            ),
            "detail": (
                "Provisional rankings are ready for review and submission to Admin."
                if stage["level2Unlocked"]
                else "Finalize all required Level 1 evaluations to unlock Level 2 ranking."
            ),
            "timestamp": now,
            "tone": "success" if stage["level2Unlocked"] else "warning",
        },
    ]
    return notes


@router.get("/stage-status")
async def get_stage_status(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_stage_status(
            current_user,
            required_threshold=settings.level1_required_finalizations,
        )
    snap = _load_workspace_snapshot()
    return build_stage_status(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        required_threshold=settings.level1_required_finalizations,
    )


@router.get("/rubric")
async def get_rubric(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(TeammateDatabase(get_supabase_client())).get_active_rubric()
    assert_supabase_schema_ready(
        settings,
        feature="Evaluation rubric lookup",
        unconfirmed_tables=("rubric_versions", "evaluation_criteria"),
    )
    return RUBRIC_DEFINITION


@router.get("/dashboard-summary")
async def get_dashboard_summary(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_dashboard_summary(
            current_user,
            required_threshold=settings.level1_required_finalizations,
        )
    snap = _load_workspace_snapshot()
    stage = build_stage_status(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        required_threshold=settings.level1_required_finalizations,
    )
    return {
        "totalRegisteredTeams": len(snap["teams"]),
        "totalSubmittedProjects": stage["submittedCount"],
        "pendingLevel1Evaluations": max(0, stage["submittedCount"] - stage["finalizedCount"]),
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
        "eventName": EVENT_NAME,
    }


@router.get("/teams")
async def list_teams(
    search: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    submission_status: str | None = Query(default=None, alias="status"),
    evaluation_status: str | None = Query(default=None, alias="evaluationStatus"),
    sort: str | None = Query(default="id"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500, alias="pageSize"),
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).list_assigned_teams_paginated(
            current_user,
            search=search,
            domain=domain,
            submission_status=submission_status,
            evaluation_status=evaluation_status,
            sort=sort,
            page=page,
            page_size=page_size,
        )
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Evaluator assigned teams listing",
        unconfirmed_tables=("evaluator_assignments", "participants", "project_links"),
    )
    snap = _load_workspace_snapshot()
    items = [
        serialize_evaluator_team(
            team=team,
            members=snap["members_by_team"].get(str(team["id"]), []),
            project=snap["projects_by_team"].get(str(team["id"])),
            evaluation=snap["evaluations_by_team"].get(str(team["id"])),
            domain_name=snap["domains_by_id"].get(str(team.get("domain_id", "")), {}).get(
                "name", "—"
            ),
        )
        for team in snap["teams"]
    ]

    if search and search.strip():
        term = search.strip().lower()
        items = [
            item
            for item in items
            if term in str(item["id"]).lower()
            or term in item["name"].lower()
            or term in (item["project"] or {}).get("title", "").lower()
            or term in (item["project"] or {}).get("domain", "").lower()
        ]

    if domain and domain != "ALL":
        items = [
            item
            for item in items
            if (item["project"] or {}).get("domain", "").lower() == domain.lower()
        ]

    if submission_status and submission_status != "ALL":
        items = [
            item
            for item in items
            if item["submissionStatus"].upper() == submission_status.upper()
        ]

    if evaluation_status and evaluation_status != "ALL":
        items = [
            item
            for item in items
            if item["level1Status"].upper() == evaluation_status.upper()
        ]

    reverse = False
    sort_key = (sort or "id").strip()
    if sort_key.startswith("-"):
        reverse = True
        sort_key = sort_key[1:]

    def _sort_value(item: dict[str, Any]) -> Any:
        if sort_key in {"projectTitle", "title"}:
            return (item["project"] or {}).get("title", "")
        if sort_key == "domain":
            return (item["project"] or {}).get("domain", "")
        return str(item.get(sort_key) or "")

    items.sort(key=_sort_value, reverse=reverse)
    total = len(items)
    start = (page - 1) * page_size
    paged = items[start : start + page_size]

    return {
        "items": paged,
        "total": total,
        "page": page,
        "pageSize": page_size,
    }


@router.get("/teams/{team_id}/project")
async def get_team_project(
    team_id: str,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_team_project_bundle(current_user, team_id)
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Evaluator team project preview",
        unconfirmed_tables=(
            "evaluator_assignments",
            "participants",
            "project_links",
            "project_documents",
        ),
    )
    snap = _load_workspace_snapshot()
    team = next((t for t in snap["teams"] if str(t["id"]) == team_id), None)
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    project = snap["projects_by_team"].get(team_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No project has been submitted for this team yet.",
        )

    domain_name = snap["domains_by_id"].get(str(team.get("domain_id", "")), {}).get(
        "name", "—"
    )
    return serialize_evaluator_team(
        team=team,
        members=snap["members_by_team"].get(team_id, []),
        project=project,
        evaluation=snap["evaluations_by_team"].get(team_id),
        domain_name=domain_name,
    )


@router.get("/teams/{team_id}/evaluation")
async def get_team_evaluation(
    team_id: str,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_team_evaluation_bundle(current_user, team_id)
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Evaluator team evaluation fetch",
        unconfirmed_tables=(
            "evaluator_assignments",
            "evaluation_scores",
            "evaluation_criteria",
            "evaluation_comments",
            "evaluation_correction_requests",
            "rubric_versions",
        ),
    )
    supabase = get_supabase_client()
    team_res = supabase.table("teams").select("id").eq("id", team_id).limit(1).execute()
    if not team_res.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    eval_res = (
        supabase.table("evaluations").select("*").eq("team_id", team_id).limit(1).execute()
    )
    eval_row = eval_res.data[0] if eval_res.data else None

    evaluator_name = _resolve_evaluator_name(
        supabase,
        eval_row,
        default_name=current_user.get("full_name") or "Evaluator",
    )

    correction_requests: list[dict[str, Any]] = []
    if eval_row and eval_row.get("correction_reason"):
        correction_requests.append(
            {
                "id": f"CORR-{eval_row['id']}",
                "teamId": team_id,
                "reason": eval_row["correction_reason"],
                "status": "PENDING_ADMIN_AUTHORIZATION",
                "requestedBy": evaluator_name,
                "requestedAt": eval_row.get("updated_at"),
            }
        )

    return {
        "teamId": team_id,
        "rubric": RUBRIC_DEFINITION,
        "evaluation": _serialize_evaluation_record(eval_row, evaluator_name=evaluator_name),
        "correctionRequests": correction_requests,
    }


@router.get("/teams/{team_id}/evaluation-detail")
async def get_team_evaluation_detail(
    team_id: str,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    """Return full EvaluationHistory detail contract for a single team."""
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_team_evaluation_detail(
            current_user,
            team_id,
            required_threshold=settings.level1_required_finalizations,
        )
    snap = _load_workspace_snapshot()
    team = next((t for t in snap["teams"] if str(t["id"]) == team_id), None)
    if not team:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    members = snap["members_by_team"].get(team_id, [])
    project = snap["projects_by_team"].get(team_id)
    eval_row = snap["evaluations_by_team"].get(team_id)
    domain_name = (
        snap["domains_by_id"].get(str(team.get("domain_id", "")), {}).get("name", "—")
    )

    supabase = get_supabase_client()
    actor_name = current_user.get("full_name") or "Evaluator"
    evaluator_name = _resolve_evaluator_name(
        supabase, eval_row, default_name=actor_name
    )

    rankings_rows = compute_rankings(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        snap["domains_by_id"],
    )
    ranking = next((row for row in rankings_rows if row["teamId"] == team_id), None)
    audit_history = _build_ranking_audit_history(
        rankings_rows, snap["rankings_by_team"], actor_name=actor_name
    )
    team_audit = [
        entry
        for entry in audit_history
        if entry.get("teamId") == team_id
        or entry.get("action") != "MANUAL_RANK_ADJUSTMENT"
    ]

    return {
        "team": serialize_evaluator_team(
            team=team,
            members=members,
            project=project,
            evaluation=eval_row,
            domain_name=domain_name,
        ),
        "evaluation": _serialize_evaluation_record(eval_row, evaluator_name=evaluator_name),
        "rubric": RUBRIC_DEFINITION,
        "ranking": ranking,
        "rankingAudit": team_audit,
        "submission": _serialize_ranking_submission(
            snap["rankings_by_team"], actor_name=actor_name
        ),
    }


def _upsert_evaluation(
    team_id: str,
    payload: EvaluationPayload,
    *,
    target_status: str,
    current_user: dict[str, Any],
) -> dict[str, Any]:
    supabase = get_supabase_client()
    team_res = supabase.table("teams").select("*").eq("id", team_id).limit(1).execute()
    if not team_res.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    proj_res = (
        supabase.table("projects").select("id").eq("team_id", team_id).limit(1).execute()
    )
    if not proj_res.data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only teams with a submitted project can be evaluated.",
        )

    existing_res = (
        supabase.table("evaluations").select("*").eq("team_id", team_id).limit(1).execute()
    )
    existing = existing_res.data[0] if existing_res.data else None
    if existing and existing.get("status") == "finalized":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evaluation is already finalized. Request an authorized correction for admin approval.",
        )
    if existing and existing.get("status") == "correction_requested":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Evaluation is locked pending admin authorization for the correction request.",
        )

    cleaned_scores, total_score = validate_and_sum_scores(
        payload.scores,
        require_all=(target_status == "finalized"),
    )
    now = utc_now_iso()
    preserved_evaluator_id = (
        str(existing["evaluator_id"])
        if existing and existing.get("evaluator_id")
        else str(current_user["id"])
    )

    record = {
        "team_id": team_id,
        "evaluator_id": preserved_evaluator_id,
        "scores": cleaned_scores,
        "total_score": total_score,
        "status": target_status,
        "comments": payload.comments.strip(),
        "updated_at": now,
    }

    if existing:
        saved_res = (
            supabase.table("evaluations")
            .update(record)
            .eq("id", existing["id"])
            .execute()
        )
    else:
        saved_res = supabase.table("evaluations").insert(record).execute()

    saved_row = (saved_res.data or [record])[0]
    next_team_stage = "completed" if target_status == "finalized" else "in_progress"
    supabase.table("teams").update({"stage_status": next_team_stage}).eq(
        "id", team_id
    ).execute()

    evaluator_name = current_user.get("full_name") or "Evaluator"
    return _serialize_evaluation_record(saved_row, evaluator_name=evaluator_name) or {}


@router.put("/teams/{team_id}/evaluation/draft")
async def save_evaluation_draft(
    team_id: str,
    payload: EvaluationPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(TeammateDatabase(get_supabase_client())).upsert_evaluation(
            current_user,
            team_id,
            scores=payload.scores,
            comments=payload.comments,
            target_status="draft",
        )
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Save evaluation draft",
        unconfirmed_tables=(
            "evaluator_assignments",
            "evaluation_scores",
            "evaluation_criteria",
            "evaluation_comments",
            "evaluation_history",
            "rubric_versions",
        ),
    )
    return _upsert_evaluation(
        team_id,
        payload,
        target_status="draft",
        current_user=current_user,
    )


@router.post("/teams/{team_id}/evaluation/finalize")
async def finalize_evaluation(
    team_id: str,
    payload: EvaluationPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(TeammateDatabase(get_supabase_client())).upsert_evaluation(
            current_user,
            team_id,
            scores=payload.scores,
            comments=payload.comments,
            target_status="finalized",
        )
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Finalize evaluation",
        unconfirmed_tables=(
            "evaluator_assignments",
            "evaluation_scores",
            "evaluation_criteria",
            "evaluation_comments",
            "evaluation_history",
            "rubric_versions",
        ),
    )
    return _upsert_evaluation(
        team_id,
        payload,
        target_status="finalized",
        current_user=current_user,
    )


@router.post("/teams/{team_id}/evaluation/correction-request")
async def request_correction(
    team_id: str,
    payload: CorrectionRequestPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).request_correction(current_user, team_id, reason=payload.reason)
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Evaluation correction request",
        unconfirmed_tables=(
            "evaluator_assignments",
            "evaluation_correction_requests",
            "evaluation_correction_history",
        ),
    )
    supabase = get_supabase_client()
    eval_res = (
        supabase.table("evaluations").select("*").eq("team_id", team_id).limit(1).execute()
    )
    if not eval_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No evaluation record exists for this team.",
        )

    existing = eval_res.data[0]
    current_status = existing.get("status")
    if current_status == "correction_requested":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A correction request is already pending admin authorization.",
        )
    if current_status != "finalized":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only finalized evaluations require a correction request; edit the draft directly.",
        )

    now = utc_now_iso()
    supabase.table("evaluations").update(
        {
            "status": "correction_requested",
            "correction_reason": payload.reason.strip(),
            "updated_at": now,
        }
    ).eq("id", existing["id"]).execute()

    return {
        "id": f"CORR-{existing['id']}",
        "teamId": team_id,
        "reason": payload.reason.strip(),
        "status": "PENDING_ADMIN_AUTHORIZATION",
        "requestedBy": current_user.get("full_name") or current_user["email"],
        "requestedAt": now,
    }


@router.get("/rankings")
async def get_rankings(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    if settings.auth_mode.lower() == "supabase":
        assert_role(current_user, "evaluator", "admin")
        return EvaluatorSupabaseAdapter(TeammateDatabase(get_supabase_client())).get_rankings(
            current_user,
            required_threshold=settings.level1_required_finalizations,
        )
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Evaluator rankings view",
        unconfirmed_tables=("evaluator_assignments", "project_submissions"),
    )
    snap = _load_workspace_snapshot()
    stage = build_stage_status(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        required_threshold=settings.level1_required_finalizations,
    )
    rows = compute_rankings(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        snap["domains_by_id"],
    )
    actor_name = current_user.get("full_name") or "Evaluator"
    audit_history = _build_ranking_audit_history(
        rows, snap["rankings_by_team"], actor_name=actor_name
    )

    submission = _serialize_ranking_submission(
        snap["rankings_by_team"], actor_name=actor_name
    )

    return {
        "stage": stage,
        "tieBreakRules": TIE_BREAK_RULES,
        "rows": rows,
        "auditHistory": audit_history,
        "submission": submission,
        "canPublishOfficialResults": False,
    }


@router.get("/ranking-history")
async def get_ranking_history(
    team_id: str | None = Query(default=None, alias="teamId"),
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> list[dict[str, Any]]:
    """Return chronological Level 2 ranking audit events, optionally scoped to a team."""
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_ranking_history(current_user, team_id=team_id)
    snap = _load_workspace_snapshot()
    rows = compute_rankings(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        snap["domains_by_id"],
    )
    actor_name = current_user.get("full_name") or "Evaluator"
    audit_history = _build_ranking_audit_history(
        rows, snap["rankings_by_team"], actor_name=actor_name
    )
    if not team_id:
        return audit_history
    return [
        entry
        for entry in audit_history
        if entry.get("teamId") == team_id
        or entry.get("action") != "MANUAL_RANK_ADJUSTMENT"
    ]


@router.patch("/rankings/{team_id}/adjust")
async def adjust_ranking(
    team_id: str,
    payload: AdjustRankPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).adjust_ranking(
            current_user,
            team_id,
            updated_rank=payload.updatedRank,
            reason=payload.reason,
            required_threshold=settings.level1_required_finalizations,
        )
    snap = _load_workspace_snapshot()
    stage = build_stage_status(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        required_threshold=settings.level1_required_finalizations,
    )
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

    rows = compute_rankings(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        snap["domains_by_id"],
    )
    target = next((r for r in rows if r["teamId"] == team_id), None)
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team is not eligible for Level 2 ranking.",
        )

    bounded_rank = max(1, min(payload.updatedRank, len(rows)))
    now = utc_now_iso()
    supabase = get_supabase_client()

    existing = snap["rankings_by_team"].get(team_id)
    record = {
        "team_id": team_id,
        "provisional_rank": target["provisionalRank"],
        "final_rank": bounded_rank,
        "manual_adjustment_reason": payload.reason.strip(),
        "submitted_to_admin": False,
        "updated_at": now,
    }
    if existing:
        supabase.table("rankings").update(record).eq("id", existing["id"]).execute()
    else:
        supabase.table("rankings").insert(record).execute()

    refreshed = _load_workspace_snapshot()
    updated_rows = compute_rankings(
        refreshed["teams"],
        refreshed["projects_by_team"],
        refreshed["evaluations_by_team"],
        refreshed["rankings_by_team"],
        refreshed["domains_by_id"],
    )
    actor_name = current_user.get("full_name") or "Evaluator"
    return {
        "rows": updated_rows,
        "auditHistory": _build_ranking_audit_history(
            updated_rows, refreshed["rankings_by_team"], actor_name=actor_name
        ),
    }


@router.post("/rankings/submit")
async def submit_rankings_to_admin(
    payload: SubmitRankingsPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).submit_rankings_to_admin(
            current_user,
            note=payload.note,
            required_threshold=settings.level1_required_finalizations,
        )
    snap = _load_workspace_snapshot()
    stage = build_stage_status(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        required_threshold=settings.level1_required_finalizations,
    )
    if not stage["level2Unlocked"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Level 2 ranking is locked until Level 1 evaluations are finalized.",
        )

    rows = compute_rankings(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        snap["domains_by_id"],
    )
    now = utc_now_iso()
    supabase = get_supabase_client()
    note = payload.note.strip()

    for row in rows:
        tid = row["teamId"]
        existing = snap["rankings_by_team"].get(tid)
        record = {
            "team_id": tid,
            "provisional_rank": row["provisionalRank"],
            "final_rank": row["finalRank"],
            "manual_adjustment_reason": (
                existing.get("manual_adjustment_reason") if existing else None
            ),
            "submitted_to_admin": True,
            "submission_note": note,
            "updated_at": now,
        }
        if existing:
            supabase.table("rankings").update(record).eq("id", existing["id"]).execute()
        else:
            supabase.table("rankings").insert(record).execute()

    return {
        "status": "SUBMITTED_TO_ADMIN",
        "submittedBy": current_user.get("full_name") or current_user["email"],
        "submittedAt": now,
        "note": note,
        "noteAboutPublication": (
            "Submission to Admin only. Official results are published exclusively by Admin."
        ),
    }


@router.post("/rankings/generate")
async def generate_evaluator_rankings(
    hackathon_id: str | None = Query(default=None, alias="hackathonId"),
    settings: Settings = Depends(get_settings),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    """
    Generate provisional L1 rankings atomically via Migration 022's
    `public.generate_l1_rankings(target_hackathon_id)` RPC using the caller's
    verified Supabase Auth JWT. Returns evaluator-scoped ranking data.
    """
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ranking generation is temporarily unavailable. Please try again later.",
        )
    if (
        not credentials
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required to generate rankings.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    rpc_client = get_user_scoped_supabase_client(credentials.credentials)
    return EvaluatorSupabaseAdapter(
        TeammateDatabase(get_supabase_client())
    ).generate_l1_rankings(
        current_user,
        hackathon_id=hackathon_id,
        rpc_client=rpc_client,
        required_threshold=settings.level1_required_finalizations,
    )


@router.get("/history")
async def get_evaluation_history(
    search: str | None = Query(default=None),
    domain: str | None = Query(default=None),
    evaluation_status: str | None = Query(default=None, alias="evaluationStatus"),
    ranking_status: str | None = Query(default=None, alias="rankingStatus"),
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> dict[str, Any]:
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        return EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).get_evaluation_history(
            current_user,
            search=search,
            domain=domain,
            evaluation_status=evaluation_status,
            ranking_status=ranking_status,
        )
    snap = _load_workspace_snapshot()
    ranking_rows = compute_rankings(
        snap["teams"],
        snap["projects_by_team"],
        snap["evaluations_by_team"],
        snap["rankings_by_team"],
        snap["domains_by_id"],
    )
    rankings_by_id = {row["teamId"]: row for row in ranking_rows}

    items: list[dict[str, Any]] = []
    for team in snap["teams"]:
        tid = str(team["id"])
        project = snap["projects_by_team"].get(tid)
        if not project:
            continue
        evaluation = snap["evaluations_by_team"].get(tid)
        ranking = rankings_by_id.get(tid)
        eval_ui_status = (
            map_db_eval_status_to_ui(evaluation.get("status"))
            if evaluation
            else "PENDING"
        )
        items.append(
            {
                "teamId": tid,
                "teamName": team.get("team_name", ""),
                "department": team.get("department", ""),
                "projectTitle": project.get("project_title", "—"),
                "domain": snap["domains_by_id"]
                .get(str(team.get("domain_id", "")), {})
                .get("name", "—"),
                "level1Marks": (
                    float(evaluation["total_score"])
                    if evaluation and evaluation.get("status") == "finalized"
                    else None
                ),
                "evaluationStatus": eval_ui_status,
                "evaluationDate": evaluation.get("updated_at") if evaluation else None,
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


@router.get("/files/{file_id}")
async def get_authorized_file(
    file_id: str,
    team_id: str | None = Query(default=None),
    mode: str | None = Query(default=None, pattern="^(stream|preview)$"),
    range_header: str | None = Header(default=None, alias="Range"),
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(EVALUATOR_OR_ADMIN),
) -> Any:
    """
    Authenticated playback/file endpoint for Evaluators and Admins.
    Only serves files explicitly associated with a registered project record.
    """
    assert_role(current_user, "evaluator", "admin")
    if settings.auth_mode.lower() == "supabase":
        if not valid_project_file_id(file_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Requested file was not found.",
            )
        matched = EvaluatorSupabaseAdapter(
            TeammateDatabase(get_supabase_client())
        ).find_authorized_project_for_file(current_user, file_id, team_id=team_id)
        return await serve_authorized_project_file(
            file_id,
            matched_project=matched,
            settings=settings,
            range_header=range_header,
            mode=mode,
            playback_service=drive_playback_service,
        )
    _guard_evaluator_supabase_mode(
        settings,
        current_user,
        feature="Authorized project file playback",
        unconfirmed_tables=("evaluator_assignments", "project_documents", "project_links"),
    )
    if not valid_project_file_id(file_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested file was not found.",
        )

    supabase = get_supabase_client()
    query = supabase.table("projects").select(
        "id, team_id, drive_file_id, demo_video_url, architecture_image, documentation, supporting_files"
    )
    if team_id:
        query = query.eq("team_id", team_id)

    projects_res = query.execute()
    matched_project = next(
        (proj for proj in (projects_res.data or []) if project_contains_file(proj, file_id)),
        None,
    )
    if not matched_project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested file ID does not belong to any registered project.",
        )

    # Confirm the owning team still exists in teams
    owner_team_id = str(matched_project.get("team_id") or "")
    team_res = (
        supabase.table("teams").select("id").eq("id", owner_team_id).limit(1).execute()
    )
    if not team_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Owning team record was not found.",
        )

    return await serve_authorized_project_file(
        file_id,
        matched_project=matched_project,
        settings=settings,
        range_header=range_header,
        mode=mode,
        playback_service=drive_playback_service,
    )
