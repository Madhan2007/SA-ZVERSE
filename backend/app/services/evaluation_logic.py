from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status

from app.services.drive_service import build_drive_preview_url

EVENT_NAME = "SA-ZVERSE-AI 2026"
EVENT_SUBTITLE = "College AI Agent Challenge"

TIE_BREAK_RULES: list[str] = [
    "Higher marks in Tool Integration and Action",
    "Higher marks in Reasoning and Decision-Making",
    "Earlier project submission timestamp",
    "Alphabetical order of Team ID",
]

RUBRIC_DEFINITION: dict[str, Any] = {
    "status": "PROPOSED",
    "approvedMaxMarks": 100,
    "notice": (
        "Proposed evaluation rubric totaling 100 marks (10, 15, 15, 10, 15, 15, 15, 5). "
        "Confirm final criteria weights with event administration."
    ),
    "criteria": [
        {
            "id": "problem_relevance",
            "label": "Problem Relevance",
            "maxMarks": 10,
            "description": (
                "Clarity of the problem statement, real-world need, and alignment with the chosen domain."
            ),
        },
        {
            "id": "agent_architecture",
            "label": "Agent Architecture and Design",
            "maxMarks": 15,
            "description": (
                "Quality, modularity, and justification of the proposed AI agent architecture."
            ),
        },
        {
            "id": "tool_integration",
            "label": "Tool Integration and Action",
            "maxMarks": 15,
            "description": (
                "Depth of tool use, function calling, API actions, and error handling in the agent loop."
            ),
        },
        {
            "id": "testing_reliability",
            "label": "Testing, Reliability and Responsible AI",
            "maxMarks": 10,
            "description": (
                "Evaluation methodology, guardrails, safety, bias mitigation, and failure handling."
            ),
        },
        {
            "id": "innovation",
            "label": "Innovation and Originality",
            "maxMarks": 15,
            "description": (
                "Novelty of approach, creative use of models and tools, and differentiated value."
            ),
        },
        {
            "id": "reasoning_decision",
            "label": "Reasoning and Decision-Making",
            "maxMarks": 15,
            "description": (
                "Planning quality, multi-step reasoning, traceability, and adaptive decision-making."
            ),
        },
        {
            "id": "working_prototype",
            "label": "Working Prototype and Demo",
            "maxMarks": 15,
            "description": (
                "Functional completeness, stability, and quality of the live demonstration."
            ),
        },
        {
            "id": "presentation",
            "label": "Presentation",
            "maxMarks": 5,
            "description": (
                "Clarity of documentation, architecture visuals, and communication of outcomes."
            ),
        },
    ],
}

CRITERIA_BY_ID: dict[str, dict[str, Any]] = {
    item["id"]: item for item in RUBRIC_DEFINITION["criteria"]
}


def validate_and_sum_scores(
    scores: dict[str, float | int | None],
    *,
    require_all: bool,
) -> tuple[dict[str, float], float]:
    """Validate criterion scores against rubric bounds and compute the total score."""
    cleaned: dict[str, float] = {}
    total = 0.0

    for key in scores:
        if key not in CRITERIA_BY_ID:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unknown rubric criterion '{key}'.",
            )

    for criterion_id, criterion in CRITERIA_BY_ID.items():
        raw_value = scores.get(criterion_id)
        if raw_value is None or raw_value == "":
            if require_all:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Criterion '{criterion['label']}' is required before finalization.",
                )
            continue

        try:
            numeric = float(raw_value)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Criterion '{criterion['label']}' must be a valid number.",
            ) from exc

        max_marks = float(criterion["maxMarks"])
        if numeric < 0 or numeric > max_marks:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Criterion '{criterion['label']}' must be between 0 and {int(max_marks)}.",
            )

        cleaned[criterion_id] = round(numeric, 2)
        total += numeric

    return cleaned, round(total, 2)


def map_db_eval_status_to_ui(db_status: str | None) -> str:
    """Convert lowercase DB evaluation status to uppercase UI status."""
    mapping = {
        "draft": "DRAFT",
        "finalized": "FINALIZED",
        "correction_requested": "CORRECTION_REQUESTED",
    }
    if not db_status:
        return "PENDING"
    return mapping.get(db_status.lower(), db_status.upper())


def split_text_items(value: str | list[str] | None) -> list[str]:
    """Split newline or comma separated text into clean list items for evaluator UI."""
    if not value:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    lines = [line.strip(" -•\t") for line in str(value).splitlines()]
    non_empty = [line for line in lines if line]
    if len(non_empty) > 1:
        return non_empty
    if "," in str(value):
        return [part.strip() for part in str(value).split(",") if part.strip()]
    return non_empty


def project_contains_file(project: dict[str, Any], file_id: str) -> bool:
    """Return True if a project row references the given Drive or local file ID."""
    if project.get("drive_file_id") == file_id:
        return True
    for field in ("architecture_image", "documentation", "supporting_files"):
        raw = project.get(field)
        entries = raw if isinstance(raw, list) else ([raw] if raw else [])
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if (
                entry.get("fileId") == file_id
                or entry.get("file_id") == file_id
                or entry.get("copiedFileId") == file_id
                or entry.get("sourceFileId") == file_id
            ):
                return True
            if entry.get("type") == "drive_folder":
                for disc in entry.get("discoveredFiles") or []:
                    if isinstance(disc, dict) and disc.get("fileId") == file_id:
                        return True
    return False


def serialize_demo_video(
    project: dict[str, Any] | None,
    file_route_prefix: str = "/api/evaluator/files",
) -> dict[str, Any] | None:
    """Normalize demo video metadata from a project row."""
    if not project:
        return None
    demo_url = project.get("demo_video_url")
    drive_file_id = project.get("drive_file_id")
    copy_record = extract_organizer_video_copy_record(project)
    is_copied = bool(copy_record and copy_record.get("copyStatus") == "copied")

    if not demo_url and not drive_file_id and not is_copied:
        return None

    effective_file_id = (
        str(copy_record.get("copiedFileId") or drive_file_id or "")
        if is_copied
        else str(drive_file_id or "")
    )
    is_drive_file = bool(
        effective_file_id and not effective_file_id.startswith("local-")
    )
    authorized_endpoint = (
        f"{file_route_prefix}/{effective_file_id}" if effective_file_id else demo_url
    )
    preview_url = (
        build_drive_preview_url(effective_file_id) if is_drive_file else ""
    )
    copied_url = (
        str(copy_record.get("copiedFileUrl") or "") if is_copied else ""
    )
    source_url = (
        str(copy_record.get("sourceVideoUrl") or demo_url or "")
        if is_copied
        else str(demo_url or "")
    )

    return {
        "fileId": effective_file_id,
        "driveFileId": effective_file_id,
        "fileName": (
            str(copy_record.get("copiedFileName"))
            if is_copied and copy_record.get("copiedFileName")
            else f"{project.get('project_title', 'demo')}-demo.mp4"
        ),
        "name": (
            f"Google Drive Demo ({effective_file_id})"
            if is_drive_file
            else "Demo Video"
        ),
        "url": copied_url or demo_url or preview_url,
        "sourceVideoUrl": source_url,
        "copiedFileId": str(copy_record.get("copiedFileId") or "") if is_copied else "",
        "copiedFileUrl": copied_url,
        "organizerFolderId": (
            str(copy_record.get("organizerFolderId") or "") if is_copied else ""
        ),
        "copyStatus": "copied" if is_copied else ("not_configured" if is_drive_file else "none"),
        "copiedToOrganizer": is_copied,
        "previewUrl": preview_url,
        "authorizedEndpoint": authorized_endpoint,
        "mimeType": (
            str(copy_record.get("mimeType") or "video/mp4")
            if is_copied
            else "video/mp4"
        ),
        "accessVerified": True if is_copied else (False if is_drive_file else None),
    }


def extract_organizer_video_copy_record(
    project: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Return the stored organizer video copy metadata from projects.supporting_files."""
    if not project:
        return None
    raw = project.get("supporting_files")
    if not raw:
        return None
    entries = raw if isinstance(raw, list) else [raw]
    for entry in entries:
        if isinstance(entry, dict) and entry.get("type") == "organizer_video_copy":
            return entry
    return None


def extract_drive_folder_record(project: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return the stored Drive folder verification record from projects.supporting_files."""
    if not project:
        return None
    raw = project.get("supporting_files")
    if not raw:
        return None
    entries = raw if isinstance(raw, list) else [raw]
    for entry in entries:
        if isinstance(entry, dict) and entry.get("type") == "drive_folder":
            return entry
    return None


def serialize_attachment_list(
    raw: Any,
    file_route_prefix: str = "/api/evaluator/files",
) -> list[dict[str, Any]]:
    """Normalize JSONB attachment field into a consistent list of dicts."""
    if not raw:
        return []
    items = raw if isinstance(raw, list) else [raw]
    normalized: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, str):
            normalized.append({"name": item.split("/")[-1] or "Attachment", "url": item})
        elif isinstance(item, dict):
            if item.get("type") in {"drive_folder", "organizer_video_copy"}:
                continue
            file_id = item.get("fileId") or item.get("file_id") or ""
            raw_url = str(item.get("url") or "")
            if file_id and (
                not raw_url
                or raw_url.startswith("/api/evaluator/files/")
                or raw_url.startswith("/api/participant/files/")
            ):
                url = f"{file_route_prefix}/{file_id}"
            else:
                url = raw_url or (f"{file_route_prefix}/{file_id}" if file_id else "")
            authorized_endpoint = (
                f"{file_route_prefix}/{file_id}" if file_id else url
            )
            normalized.append(
                {
                    "fileId": file_id,
                    "name": item.get("name") or item.get("fileName") or "Attachment",
                    "fileName": item.get("fileName") or item.get("name") or "Attachment",
                    "url": url,
                    "mimeType": item.get("mimeType") or item.get("mime_type") or "",
                    "category": item.get("category") or "",
                    "previewUrl": item.get("previewUrl") or "",
                    "authorizedEndpoint": authorized_endpoint,
                }
            )
    return normalized


def build_stage_status(
    teams: list[dict[str, Any]],
    projects_by_team: dict[str, dict[str, Any]],
    evaluations_by_team: dict[str, dict[str, Any]],
    rankings_by_team: dict[str, dict[str, Any]],
    required_threshold: int = 0,
) -> dict[str, Any]:
    """Compute Level 1 completion progress and Level 2 unlock state."""
    submitted_ids = [t["id"] for t in teams if t["id"] in projects_by_team]
    submitted_count = len(submitted_ids)
    finalized_count = sum(
        1
        for tid in submitted_ids
        if evaluations_by_team.get(tid, {}).get("status") == "finalized"
    )
    required = required_threshold if required_threshold > 0 else max(1, submitted_count)
    unlocked = submitted_count >= required and finalized_count >= required

    submitted_to_admin = any(
        bool(r.get("submitted_to_admin")) for r in rankings_by_team.values()
    )

    return {
        "currentStage": "LEVEL_2" if unlocked else "LEVEL_1",
        "currentStageLabel": "Level 2 · Ranking" if unlocked else "Level 1 · Technical Evaluation",
        "requiredFinalizations": required,
        "finalizedCount": finalized_count,
        "submittedCount": submitted_count,
        "level2Unlocked": unlocked,
        "rankingSubmissionStatus": (
            "SUBMITTED_TO_ADMIN" if submitted_to_admin else "NOT_SUBMITTED"
        ),
        "tieBreakRules": TIE_BREAK_RULES,
        "eventName": EVENT_NAME,
        "eventSubtitle": EVENT_SUBTITLE,
    }


def compute_rankings(
    teams: list[dict[str, Any]],
    projects_by_team: dict[str, dict[str, Any]],
    evaluations_by_team: dict[str, dict[str, Any]],
    rankings_by_team: dict[str, dict[str, Any]],
    domains_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Compute provisional ranks using backend tie-break rules and apply
    any persisted manual rank overrides from the rankings table.
    """
    eligible: list[dict[str, Any]] = []
    for team in teams:
        tid = team["id"]
        project = projects_by_team.get(tid)
        evaluation = evaluations_by_team.get(tid)
        if not project or not evaluation or evaluation.get("status") != "finalized":
            continue

        scores = evaluation.get("scores") or {}
        total_score = float(evaluation.get("total_score") or 0)
        domain_name = domains_by_id.get(team.get("domain_id", ""), {}).get("name", "—")
        eligible.append(
            {
                "teamId": tid,
                "teamName": team.get("team_name", ""),
                "projectTitle": project.get("project_title", "—"),
                "domain": domain_name,
                "level1TotalMarks": total_score,
                "toolIntegrationMarks": float(scores.get("tool_integration") or 0),
                "reasoningMarks": float(scores.get("reasoning_decision") or 0),
                "submittedAt": project.get("created_at") or team.get("created_at") or "",
            }
        )

    # Tie-break order: total score DESC, tool_integration DESC, reasoning_decision DESC,
    # earlier submission ASC, teamId ASC.
    eligible.sort(
        key=lambda row: (
            -row["level1TotalMarks"],
            -row["toolIntegrationMarks"],
            -row["reasoningMarks"],
            row["submittedAt"],
            row["teamId"],
        )
    )

    for idx, row in enumerate(eligible, start=1):
        row["provisionalRank"] = idx

    ordered_ids = [row["teamId"] for row in eligible]
    submitted_to_admin = any(
        bool(r.get("submitted_to_admin")) for r in rankings_by_team.values()
    )

    overrides = [
        (tid, rankings_by_team[tid])
        for tid in ordered_ids
        if tid in rankings_by_team and rankings_by_team[tid].get("manual_adjustment_reason")
    ]
    overrides.sort(key=lambda item: str(item[1].get("updated_at") or ""))

    for tid, record in overrides:
        target_rank = record.get("final_rank") or record.get("provisional_rank")
        if not target_rank or tid not in ordered_ids:
            continue
        ordered_ids.remove(tid)
        target_idx = max(0, min(int(target_rank) - 1, len(ordered_ids)))
        ordered_ids.insert(target_idx, tid)

    final_rank_map = {tid: idx for idx, tid in enumerate(ordered_ids, start=1)}

    rows: list[dict[str, Any]] = []
    for row in eligible:
        tid = row["teamId"]
        record = rankings_by_team.get(tid)
        has_override = bool(record and record.get("manual_adjustment_reason"))
        if submitted_to_admin:
            r_status = "SUBMITTED_TO_ADMIN"
        elif has_override:
            r_status = "MANUALLY_ADJUSTED"
        else:
            r_status = "PROVISIONAL"

        rows.append(
            {
                **row,
                "finalRank": final_rank_map[tid],
                "manualAdjustment": (
                    {
                        "teamId": tid,
                        "previousRank": row["provisionalRank"],
                        "updatedRank": final_rank_map[tid],
                        "reason": record["manual_adjustment_reason"],
                        "timestamp": record.get("updated_at"),
                    }
                    if has_override and record
                    else None
                ),
                "rankingStatus": r_status,
            }
        )

    rows.sort(key=lambda r: r["finalRank"])
    return rows


def serialize_evaluator_team(
    team: dict[str, Any],
    members: list[dict[str, Any]],
    project: dict[str, Any] | None,
    evaluation: dict[str, Any] | None,
    domain_name: str,
) -> dict[str, Any]:
    """Serialize a team + project record in the shape expected by Evaluator UI components."""
    has_project = project is not None
    submission_status = "SUBMITTED" if has_project else "NOT_SUBMITTED"
    if not has_project:
        level1_status = "NOT_SUBMITTED"
    elif evaluation:
        level1_status = map_db_eval_status_to_ui(evaluation.get("status"))
    else:
        level1_status = "PENDING"

    serialized_members = [
        {
            "id": m.get("id"),
            "name": m.get("name", ""),
            "email": m.get("email", ""),
            "phone": m.get("phone", ""),
            "role": "Member",
        }
        for m in members
    ]
    if team.get("leader_name"):
        serialized_members.insert(
            0,
            {
                "name": team["leader_name"],
                "email": team.get("leader_email", ""),
                "phone": team.get("leader_phone", ""),
                "role": "Team Leader",
            },
        )

    serialized_project: dict[str, Any] | None = None
    if project:
        arch_list = serialize_attachment_list(project.get("architecture_image"))
        doc_list = serialize_attachment_list(project.get("documentation"))
        sup_list = serialize_attachment_list(project.get("supporting_files"))
        demo_video = serialize_demo_video(project)
        folder_record = extract_drive_folder_record(project)
        copy_record = extract_organizer_video_copy_record(project)
        is_copied = bool(copy_record and copy_record.get("copyStatus") == "copied")
        presentations = [item for item in sup_list if item.get("category") == "presentation"]

        serialized_project = {
            "id": project.get("id"),
            "teamId": team["id"],
            "title": project.get("project_title", ""),
            "projectTitle": project.get("project_title", ""),
            "domain": domain_name,
            "problemStatement": project.get("problem_statement", ""),
            "objectives": split_text_items(project.get("objectives")),
            "techStack": split_text_items(project.get("technologies")),
            "modelsAndTools": [],
            "githubUrl": project.get("github_url", ""),
            "websiteUrl": project.get("website_url", ""),
            "demoVideoUrl": (
                copy_record.get("copiedFileUrl")
                if is_copied and copy_record.get("copiedFileUrl")
                else project.get("demo_video_url")
            ),
            "sourceVideoUrl": project.get("demo_video_url"),
            "copiedVideoUrl": copy_record.get("copiedFileUrl") if is_copied else None,
            "organizerVideoCopy": copy_record,
            "demoVideoStatus": (
                "Copied"
                if is_copied
                else "Submitted"
                if (project.get("demo_video_url") or project.get("drive_file_id"))
                else "Not Submitted"
            ),
            "demoVideoAccessVerified": demo_video.get("accessVerified") if demo_video else None,
            "driveFileId": project.get("drive_file_id"),
            "driveFolderUrl": folder_record.get("folderUrl") if folder_record else None,
            "driveFolderId": folder_record.get("folderId") if folder_record else None,
            "driveFolder": folder_record,
            "architectureImageUrl": arch_list[0]["url"] if arch_list else None,
            "architectureImages": arch_list,
            "documentation": doc_list[0] if doc_list else None,
            "documentationFiles": doc_list,
            "presentation": presentations[0] if presentations else None,
            "demoVideo": demo_video,
            "supportingFiles": sup_list,
        }

    return {
        "id": team["id"],
        "name": team.get("team_name", ""),
        "college": team.get("college_name", ""),
        "department": team.get("department", ""),
        "registrationCode": team.get("registration_code") or f"REG-{str(team['id'])[:8].upper()}",
        "registeredAt": team.get("created_at"),
        "submissionStatus": submission_status,
        "submittedAt": project.get("created_at") if project else None,
        "level1Status": level1_status,
        "level1TotalMarks": (
            float(evaluation["total_score"])
            if evaluation and evaluation.get("status") == "finalized"
            else None
        ),
        "members": serialized_members,
        "project": serialized_project,
    }


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
