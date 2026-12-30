from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from postgrest.exceptions import APIError
from app.services.drive_service import STORED_DOCUMENT_ID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials

from app.core.auth import bearer_scheme, require_roles
from app.core.authorization import assert_role
from app.core.config import Settings, get_settings
from app.models.admin import (
    AdminAnnouncementCreatePayload,
    AdminDashboardResponse,
    AdminDomainCreatePayload,
    CorrectionApprovalPayload,
    EvaluatorAccessStatusPayload,
    HackathonRegistrationStatusPayload,
    RankingApprovePayload,
    RankingPublishPayload,
    RankingRejectPayload,
)
from app.repositories.teammate_schema import TeammateDatabase
from app.services.teammate_adapters import AdminSupabaseAdapter
from app.services.evaluation_logic import (
    EVENT_NAME,
    EVENT_SUBTITLE,
    RUBRIC_DEFINITION,
    build_stage_status,
    compute_rankings,
    extract_organizer_video_copy_record,
    map_db_eval_status_to_ui,
    serialize_attachment_list,
    serialize_demo_video,
    utc_now_iso,
)
from app.services.supabase_client import (
    get_supabase_client,
    get_user_scoped_supabase_client,
)

router = APIRouter(prefix="/api/admin", tags=["Admin"])


@router.get("/dashboard", response_model=AdminDashboardResponse)
async def get_admin_dashboard(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> AdminDashboardResponse:
    """
    Aggregate teams, projects (with normalized demoVideo), evaluations, and
    rankings for the Admin dashboard.
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() == "supabase":
        adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        return AdminDashboardResponse(
            **adapter.get_dashboard(
                current_user,
                required_threshold=settings.level1_required_finalizations,
            )
        )
    supabase = get_supabase_client()
    teams = supabase.table("teams").select("*").order("created_at").execute().data or []
    members = supabase.table("team_members").select("*").execute().data or []
    projects = supabase.table("projects").select("*").execute().data or []
    evaluations = supabase.table("evaluations").select("*").execute().data or []
    rankings = supabase.table("rankings").select("*").execute().data or []
    domains = supabase.table("domains").select("*").order("name").execute().data or []
    evaluators = (
        supabase.table("users")
        .select("id, full_name, email, role")
        .eq("role", "evaluator")
        .limit(1)
        .execute()
        .data
        or []
    )

    members_by_team: dict[str, list[dict[str, Any]]] = {}
    for member in members:
        members_by_team.setdefault(str(member["team_id"]), []).append(member)

    projects_by_team = {str(p["team_id"]): p for p in projects}
    evaluations_by_team = {str(e["team_id"]): e for e in evaluations}
    rankings_by_team = {str(r["team_id"]): r for r in rankings}
    domains_by_id = {str(d["id"]): d for d in domains}

    stage = build_stage_status(
        teams,
        projects_by_team,
        evaluations_by_team,
        rankings_by_team,
        required_threshold=settings.level1_required_finalizations,
    )
    computed_rankings = compute_rankings(
        teams,
        projects_by_team,
        evaluations_by_team,
        rankings_by_team,
        domains_by_id,
    )
    ranking_by_team_id = {row["teamId"]: row for row in computed_rankings}

    submitted_to_admin = stage["rankingSubmissionStatus"] == "SUBMITTED_TO_ADMIN"
    publication_status = (
        "Submitted for Admin Review"
        if submitted_to_admin
        else "Pending Level 2 Submission"
    )

    admin_teams: list[dict[str, Any]] = []
    for team in teams:
        tid = str(team["id"])
        project = projects_by_team.get(tid)
        evaluation = evaluations_by_team.get(tid)
        ranking_row = ranking_by_team_id.get(tid)
        team_members = members_by_team.get(tid, [])
        domain_name = domains_by_id.get(str(team.get("domain_id", "")), {}).get(
            "name", ""
        )

        normalized_project: dict[str, Any] | None = None
        if project:
            demo_video_meta = serialize_demo_video(project)
            copy_record = extract_organizer_video_copy_record(project)
            is_copied = bool(copy_record and copy_record.get("copyStatus") == "copied")
            normalized_project = {
                "id": str(project["id"]),
                "projectTitle": project.get("project_title", ""),
                "domain": domain_name,
                "problemStatement": project.get("problem_statement", ""),
                "objectives": project.get("objectives", ""),
                "technologies": project.get("technologies", ""),
                "githubUrl": project.get("github_url", ""),
                "demoVideo": demo_video_meta,
                "demoVideoUrl": (
                    copy_record.get("copiedFileUrl")
                    if is_copied and copy_record.get("copiedFileUrl")
                    else project.get("demo_video_url")
                ),
                "sourceVideoUrl": project.get("demo_video_url"),
                "copiedVideoUrl": copy_record.get("copiedFileUrl") if is_copied else None,
                "organizerVideoCopy": copy_record,
                "demo_video_url": project.get("demo_video_url"),
                "drive_file_id": project.get("drive_file_id"),
                "demoVideoStatus": (
                    "Copied"
                    if is_copied
                    else "Submitted"
                    if (project.get("demo_video_url") or project.get("drive_file_id"))
                    else "Not Submitted"
                ),
                "demoVideoAccessVerified": (
                    demo_video_meta.get("accessVerified") if demo_video_meta else None
                ),
                "architectureImage": serialize_attachment_list(
                    project.get("architecture_image")
                ),
                "documentation": serialize_attachment_list(project.get("documentation")),
                "supportingFiles": serialize_attachment_list(
                    project.get("supporting_files")
                ),
            }

        admin_teams.append(
            {
                "teamId": tid,
                "teamName": team.get("team_name", ""),
                "teamSize": str(team.get("team_size", len(team_members) + 1)),
                "collegeName": team.get("college_name", ""),
                "department": team.get("department", ""),
                "leaderName": team.get("leader_name", ""),
                "leaderEmail": team.get("leader_email", ""),
                "leaderPhone": team.get("leader_phone", ""),
                "registrationStatus": "Registered",
                "submissionStatus": "Submitted" if project else "Pending",
                "level1Status": (
                    map_db_eval_status_to_ui(evaluation.get("status"))
                    if evaluation
                    else "PENDING"
                ),
                "level2Status": (
                    ranking_row["rankingStatus"] if ranking_row else "PENDING"
                ),
                "members": [
                    {
                        "name": m.get("name", ""),
                        "email": m.get("email", ""),
                        "phone": m.get("phone", ""),
                    }
                    for m in team_members
                ],
                "project": normalized_project,
            }
        )

    evaluator_user = evaluators[0] if evaluators else None
    pending_evals = max(0, stage["submittedCount"] - stage["finalizedCount"])

    recommendations = [
        {
            "teamId": row["teamId"],
            "teamName": row["teamName"],
            "recommendedRank": f"#{row['finalRank']}",
            "rationale": (
                row["manualAdjustment"]["reason"]
                if row.get("manualAdjustment")
                else f"Level 1 score: {row['level1TotalMarks']} / 100"
            ),
            "status": row["rankingStatus"],
        }
        for row in computed_rankings
    ]

    history_entries = [
        {
            "id": f"HIST-{r['id']}",
            "action": (
                "SUBMITTED_TO_ADMIN"
                if r.get("submitted_to_admin")
                else "MANUAL_RANK_ADJUSTMENT"
                if r.get("manual_adjustment_reason")
                else "RANK_RECORDED"
            ),
            "actor": evaluator_user["full_name"] if evaluator_user else "Evaluator",
            "details": (
                r.get("manual_adjustment_reason")
                or r.get("submission_note")
                or f"Provisional rank #{r.get('provisional_rank')}"
            ),
            "createdAt": r.get("updated_at"),
        }
        for r in rankings
    ]

    return AdminDashboardResponse(
        overview={
            "totalRegisteredTeams": len(teams),
            "projectSubmissions": stage["submittedCount"],
            "evaluationsCompleted": stage["finalizedCount"],
            "pendingEvaluations": pending_evals,
            "resultsPublicationStatus": publication_status,
        },
        teams=admin_teams,
        evaluations=evaluations,
        rankings=computed_rankings,
        evaluator={
            "account": (
                {
                    "name": evaluator_user.get("full_name", ""),
                    "email": evaluator_user.get("email", ""),
                    "status": "Active",
                }
                if evaluator_user
                else None
            ),
            "level1Progress": {
                "completed": stage["finalizedCount"],
                "pending": pending_evals,
                "total": stage["submittedCount"],
                "status": "Completed" if stage["level2Unlocked"] else "In Progress",
            },
            "level2Progress": {
                "completed": len(computed_rankings) if submitted_to_admin else 0,
                "pending": 0 if submitted_to_admin else len(computed_rankings),
                "total": len(computed_rankings),
                "status": "Submitted" if submitted_to_admin else "Awaiting Submission",
            },
        },
        ranking={
            "level1Completion": {
                "completed": stage["finalizedCount"],
                "pending": pending_evals,
                "total": stage["submittedCount"],
                "status": "Completed" if stage["level2Unlocked"] else "In Progress",
            },
            "recommendations": recommendations,
            "publicationStatus": publication_status,
            "history": history_entries,
        },
        settings={
            "eventConfiguration": {
                "eventName": EVENT_NAME,
                "eventSubtitle": EVENT_SUBTITLE,
                "currentStage": stage["currentStageLabel"],
                "level1RequiredFinalizations": stage["requiredFinalizations"],
            },
            "domains": [
                {"name": d["name"], "status": "Active"} for d in domains
            ],
            "rubric": RUBRIC_DEFINITION,
            "announcements": [],
        },
        permissions={
            "canManageEvaluatorAccess": True,
            "canApprovePublication": True,
            "canRejectPublication": True,
            "canPublishResults": False,
            "canManageSettings": True,
        },
    )


@router.get("/supabase/summary")
async def get_admin_supabase_summary(
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only read-only overview using STRICTLY confirmed columns across the
    7 verified tables in the teammate's Supabase schema (`.range()` paginated),
    including team-size integrity checks against MAX_TEAM_SIZE = 2.
    """
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.get_summary(current_user)


@router.get("/supabase/teams")
async def get_admin_supabase_teams(
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Admin-only paginated teams + member counts + project summary (confirmed columns only)."""
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.list_teams_overview(current_user)


@router.get("/supabase/rankings")
async def get_admin_supabase_rankings(
    hackathon_id: str | None = Query(default=None, alias="hackathonId"),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Admin-only rankings joined with projects, teams, and evaluations (confirmed columns only)."""
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.list_rankings_overview(current_user, hackathon_id=hackathon_id)


@router.post("/supabase/rankings/generate")
async def generate_admin_supabase_rankings(
    hackathon_id: str = Query(..., alias="hackathonId", min_length=1),
    settings: Settings = Depends(get_settings),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only L1 ranking generation executing the atomic PostgreSQL RPC
    `public.generate_l1_rankings(target_hackathon_id)` from migration `020`
    using the caller's verified Supabase Auth JWT (so `auth.uid()` and
    `public.is_admin()` are enforced in-database).
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ranking generation is temporarily unavailable. Please try again later.",
        )
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required to generate rankings.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    rpc_client = get_user_scoped_supabase_client(credentials.credentials)
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.generate_l1_rankings(
        current_user, hackathon_id, rpc_client=rpc_client
    )


@router.get("/hackathons/{hackathon_id}/registration-status")
async def get_hackathon_registration_status(
    hackathon_id: str,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Admin-only lookup of a hackathon's current registration status and window."""
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration control is temporarily unavailable. Please try again later.",
        )
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.get_hackathon_registration_status(current_user, hackathon_id)


@router.patch("/hackathons/{hackathon_id}/registration-status")
async def update_hackathon_registration_status(
    hackathon_id: str,
    payload: HackathonRegistrationStatusPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only control to transition hackathon registration status between
    `draft`, `registration_open`, and `registration_closed`. Preserves
    `max_team_size`, dates, and all existing team/project/evaluation records.
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration control is temporarily unavailable. Please try again later.",
        )
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.update_hackathon_registration_status(
        current_user,
        hackathon_id,
        new_status=payload.status,
    )


@router.patch("/evaluators/{evaluator_id}/access")
async def update_evaluator_access(
    evaluator_id: str,
    payload: EvaluatorAccessStatusPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only control to enable or disable an evaluator account via
    `profiles.account_status` (`active` or `disabled`). Preserves all
    evaluator assignments and evaluation history.
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Evaluator access control is temporarily unavailable. Please try again later.",
        )
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.update_evaluator_access(
        current_user,
        evaluator_id,
        account_status=payload.status,
    )


@router.post("/rankings/approve")
async def approve_admin_rankings(
    payload: RankingApprovePayload,
    settings: Settings = Depends(get_settings),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only atomic approval of submitted L1 rankings via Migration 025 RPC
    `public.approve_hackathon_rankings(uuid, text)` executed with the caller's
    verified Supabase JWT (`auth.uid()` and `public.is_admin()` enforced in DB).
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ranking approval is temporarily unavailable. Please try again later.",
        )
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required to approve rankings.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    rpc_client = get_user_scoped_supabase_client(credentials.credentials)
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.approve_rankings(
        current_user,
        payload.hackathon_id,
        note=payload.note,
        rpc_client=rpc_client,
    )


@router.post("/rankings/reject")
async def reject_admin_rankings(
    payload: RankingRejectPayload,
    settings: Settings = Depends(get_settings),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only atomic rejection of submitted L1 rankings via Migration 025 RPC
    `public.reject_hackathon_rankings(uuid, text)`. Requires a non-empty reason
    and resets `submitted_to_admin = false` so evaluators can revise/resubmit.
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ranking rejection is temporarily unavailable. Please try again later.",
        )
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required to reject rankings.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    rpc_client = get_user_scoped_supabase_client(credentials.credentials)
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.reject_rankings(
        current_user,
        payload.hackathon_id,
        reason=payload.reason,
        rpc_client=rpc_client,
    )


@router.post("/rankings/publish")
async def publish_admin_rankings(
    payload: RankingPublishPayload,
    settings: Settings = Depends(get_settings),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only atomic publication of approved rankings via Migration 025 RPC
    `public.publish_hackathon_rankings(uuid, text)`. Requires all ranking rows
    to be submitted and explicitly approved by Admin first.
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ranking publication is temporarily unavailable. Please try again later.",
        )
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token is required to publish rankings.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    rpc_client = get_user_scoped_supabase_client(credentials.credentials)
    adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.publish_rankings(
        current_user,
        payload.hackathon_id,
        note=payload.note,
        rpc_client=rpc_client,
    )


@router.post("/domains", status_code=status.HTTP_201_CREATED)
async def create_admin_domain(
    payload: AdminDomainCreatePayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Admin-only creation of a project domain in `public.domains`."""
    assert_role(current_user, "admin")
    name = payload.name.strip()
    description = payload.description.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Domain name is required.",
        )
    sb = get_supabase_client()
    existing = sb.table("domains").select("id, name").ilike("name", name).limit(1).execute()
    if existing.data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Domain '{name}' already exists.",
        )
    try:
        res = (
            sb.table("domains")
            .insert({"name": name, "description": description, "is_active": True})
            .execute()
        )
    except Exception as exc:
        err_text = str(exc).lower()
        if "23505" in err_text or "duplicate" in err_text or "unique" in err_text:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Domain '{name}' already exists.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create project domain.",
        ) from exc

    row = (res.data or [{}])[0]
    return {
        "id": str(row.get("id") or ""),
        "name": str(row.get("name") or name),
        "description": str(row.get("description") or description),
        "status": "Active" if row.get("is_active", True) else "Inactive",
    }


@router.post("/announcements", status_code=status.HTTP_201_CREATED)
async def create_admin_announcement(
    payload: AdminAnnouncementCreatePayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only creation of an event announcement in `public.announcements`.
    `created_by` is strictly bound to the authenticated Admin UUID.
    """
    assert_role(current_user, "admin")
    title = payload.title.strip()
    message = payload.message.strip()
    if not title or not message:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Announcement title and message are required.",
        )
    now = utc_now_iso()
    record: dict[str, Any] = {
        "title": title,
        "message": message,
        "target_audience": payload.target_audience,
        "announcement_status": payload.announcement_status,
        "created_by": str(current_user["id"]),
        "published_at": now if payload.announcement_status == "published" else None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = get_supabase_client().table("announcements").insert(record).execute()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create announcement.",
        ) from exc
    row = (res.data or [record])[0]
    return {
        "id": str(row.get("id") or ""),
        "title": str(row.get("title") or title),
        "message": str(row.get("message") or message),
        "targetAudience": str(row.get("target_audience") or payload.target_audience),
        "status": str(row.get("announcement_status") or payload.announcement_status),
        "createdAt": row.get("published_at") or row.get("created_at") or now,
    }


@router.post("/evaluations/{team_id}/correction-approval")
async def approve_evaluation_correction(
    team_id: str,
    payload: CorrectionApprovalPayload,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """
    Admin-only workflow to approve (reopen as draft) or reject (restore finalized)
    a pending evaluation correction request while preserving evaluator attribution
    and existing evaluation scores/comments.
    """
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() == "supabase":
        adapter = AdminSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        return adapter.decide_correction_request(
            current_user,
            team_id,
            approved=payload.approved,
            note=payload.note,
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
    if existing.get("status") != "correction_requested":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This evaluation does not have a pending correction request.",
        )

    now = utc_now_iso()
    next_eval_status = "draft" if payload.approved else "finalized"
    next_team_stage = "in_progress" if payload.approved else "completed"

    supabase.table("evaluations").update(
        {
            "status": next_eval_status,
            "updated_at": now,
        }
    ).eq("id", existing["id"]).execute()
    supabase.table("teams").update({"stage_status": next_team_stage}).eq(
        "id", team_id
    ).execute()

    return {
        "teamId": team_id,
        "approved": payload.approved,
        "status": map_db_eval_status_to_ui(next_eval_status),
        "evaluatorId": str(existing.get("evaluator_id") or ""),
        "note": payload.note.strip(),
        "updatedAt": now,
    }


class ParticipantRemoval(BaseModel):
    action: Literal["preview", "delete", "force_delete"]
    phrase: str | None = None
    participant_id: UUID | None = None
    email: str | None = None
    revision: str | None = None


@router.post("/teams/{team_id}/participant-removal")
def participant_removal(
    team_id: UUID,
    payload: ParticipantRemoval,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("admin")),
):
    assert_role(current_user, "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(409, "Participant removal requires Supabase.")
    client = get_supabase_client()
    args = {"actor": str(current_user["id"]), "tid": str(team_id)}
    try:
        if payload.action == "preview":
            rows = client.table("team_members").select("participant_id").eq("team_id", str(team_id)).execute().data
            return {"members": [
                client.rpc("admin_force_delete_participant", {**args, "pid": row["participant_id"]}).execute().data
                for row in rows
            ]}
        if not payload.participant_id or not payload.email or not payload.revision:
            raise HTTPException(422, "Review the participant and type their email to confirm.")
        rpc = "admin_delete_participant"
        if payload.action == "force_delete":
            if payload.phrase != "FORCE DELETE":
                raise HTTPException(422, "Type FORCE DELETE to confirm.")
            rpc = "admin_force_delete_participant"
            args["phrase"] = payload.phrase
        result = client.rpc(rpc, {
            **args, "pid": str(payload.participant_id),
            "confirmation": payload.email, "revision": payload.revision,
        }).execute().data
    except APIError as exc:
        raise HTTPException(409, "Deletion unavailable. Refresh and check the team, roles and evaluation status.") from exc
    if not result or result.get("deleted") is not True:
        raise HTTPException(502, "Could not confirm deletion. Refresh the dashboard.")
    files = result.get("files") or []
    pending = bool(files)
    if files and all(STORED_DOCUMENT_ID.fullmatch(key) for key in files):
        try:
            removed = client.storage.from_("project-documents").remove(files)
            if {item["name"] for item in removed} == set(files):
                client.table("participant_deletion_log").update({"pending_files": []}).eq("id", result["receipt"]).execute()
                pending = False
        except Exception:
            # Storage is outside the SQL transaction. Keep the receipt for manual retry.
            pending = True
    return {"deleted": True, "cleanupPending": pending, "receipt": result["receipt"]}
