from __future__ import annotations

import json
import logging
import re
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from app.services.team_names import NAME_TAKEN, name_available, name_conflict, named_team, require_available_name
from app.services.submission_files import (
    MAX_DOCUMENT_UPLOAD_BYTES, check_project_files, uses_hosted_storage,
)
from app.services.drive_service import verify_public_video
from app.core.auth import require_roles
from app.core.authorization import (
    assert_can_accept_team_invitation,
    assert_can_add_team_member,
    assert_role,
    assert_supabase_schema_ready,
    assert_team_size_within_limit,
)
from app.core.config import Settings, get_settings
from app.repositories.teammate_schema import TeammateDatabase
from app.services.teammate_adapters import ParticipantSupabaseAdapter
from app.models.participant import (
    DemoVideoSubmissionRequest,
    DriveFolderSubmissionRequest,
    RegistrationRequest,
    TeamJoinRequest,
    TeamMemberInput,
)
from app.services.drive_service import (
    valid_project_file_id,
    MAX_VIDEO_UPLOAD_BYTES,
    build_drive_preview_url,
    drive_playback_service,
    extract_google_drive_file_id,
    extract_google_drive_folder_id,
    serve_authorized_project_file,
)
from app.services.evaluation_logic import (
    extract_drive_folder_record,
    extract_organizer_video_copy_record,
    project_contains_file,
    serialize_attachment_list,
    serialize_demo_video,
    utc_now_iso,
)
from app.services.supabase_client import get_supabase_client
from app.services.team_membership import (
    MAX_ADDITIONAL_TEAM_MEMBERS,
    TEAM_FULL_ERROR_MESSAGE,
    invitation_mutation_lock,
    leader_registration_lock,
    team_mutation_lock,
)

router = APIRouter(prefix="/api/participant", tags=["Participant"])
logger = logging.getLogger(__name__)


_UPLOAD_CHUNK_BYTES = 1024 * 1024

import threading as _threading

_DEMO_VIDEO_COPY_LOCKS: dict[str, _threading.Lock] = {}
_DEMO_VIDEO_COPY_LOCKS_GUARD = _threading.Lock()


def _get_demo_video_copy_lock(project_id: str) -> _threading.Lock:
    key = str(project_id or "").strip()
    with _DEMO_VIDEO_COPY_LOCKS_GUARD:
        lock = _DEMO_VIDEO_COPY_LOCKS.get(key)
        if lock is None:
            lock = _threading.Lock()
            _DEMO_VIDEO_COPY_LOCKS[key] = lock
        return lock


def _existing_verified_copy_for_source(
    adapter: ParticipantSupabaseAdapter,
    project_id: str,
    source_file_id: str,
) -> dict[str, Any] | None:
    """Return existing copied submission metadata if it already copied this exact Drive file ID."""
    sub = adapter.db.project_submissions.get_by_project(project_id)
    if not sub:
        return None
    if str(sub.get("copy_status") or "").strip().lower() != "copied":
        return None
    copied_id = str(sub.get("copied_file_id") or "").strip()
    if not copied_id:
        return None
    existing_source_url = str(sub.get("source_video_url") or sub.get("video_url") or "").strip()
    if not existing_source_url:
        return None
    try:
        existing_source_id = extract_google_drive_file_id(existing_source_url)
    except ValueError:
        return None
    if existing_source_id != source_file_id:
        return None
    return sub


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _resolve_domain(domain_value: str) -> dict[str, Any]:
    supabase = get_supabase_client()
    cleaned = domain_value.strip()

    if _is_uuid(cleaned):
        res = supabase.table("domains").select("*").eq("id", cleaned).limit(1).execute()
        if res.data:
            return res.data[0]

    res_by_name = (
        supabase.table("domains").select("*").ilike("name", cleaned).limit(1).execute()
    )
    if res_by_name.data:
        return res_by_name.data[0]

    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"Selected domain '{domain_value}' does not exist.",
    )


def _resolve_leader_id(current_user: dict[str, Any]) -> str:
    """Bind registration ownership strictly to the authenticated user."""
    user_id = current_user.get("id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user identity is missing.",
        )
    return str(user_id)


async def _upload_document_to_supabase_storage(
    upload: UploadFile,
    *,
    file_route_prefix: str = "/api/participant/files",
    max_bytes: int = MAX_DOCUMENT_UPLOAD_BYTES,
) -> dict[str, Any]:
    original_name = Path(upload.filename or "documentation").name
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", original_name)[-200:] or "documentation"
    chunks: list[bytes] = []
    total_bytes = 0
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Uploaded documentation exceeds the 15 MB maximum file size.",
            )
        chunks.append(chunk)

    if total_bytes == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The uploaded documentation file is empty.",
        )

    object_name = f"sb-{uuid.uuid4().hex}_{safe_name}"
    content_type = "application/octet-stream"
    data = b"".join(chunks)
    sb = get_supabase_client()
    try:
        buckets = sb.storage.list_buckets() or []
        if not any(getattr(b, "name", None) == "project-documents" for b in buckets):
            sb.storage.create_bucket("project-documents", options={"public": False})
    except Exception:
        pass

    try:
        sb.storage.from_("project-documents").upload(
            object_name,
            data,
            file_options={"content-type": content_type},
        )
    except Exception as exc:
        logger.exception("Supabase Storage upload failed for %s", object_name)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not store the uploaded documentation file. Please try again.",
        ) from exc

    return {
        "fileId": object_name,
        "name": original_name,
        "size": total_bytes,
        "mimeType": content_type,
        "url": f"{file_route_prefix}/{object_name}",
    }


async def _persist_uploaded_file(
    upload: UploadFile,
    upload_root: Path,
    *,
    file_route_prefix: str = "/api/evaluator/files",
    max_bytes: int = MAX_DOCUMENT_UPLOAD_BYTES,
    created_paths: list[Path] | None = None,
) -> dict[str, Any]:
    file_id = f"local-{uuid.uuid4().hex}"
    original_name = Path(upload.filename or "attachment").name
    safe_name = "".join(
        ch if ch.isalnum() or ch in {".", "-", "_"} else "_" for ch in original_name
    )
    chunks: list[bytes] = []
    total_bytes = 0
    while True:
        chunk = await upload.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total_bytes += len(chunk)
        if max_bytes == MAX_VIDEO_UPLOAD_BYTES and total_bytes >= max_bytes:
            raise HTTPException(413, "Demo video must be less than 100 MB.")
        if total_bytes > max_bytes:
            limit_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded file '{original_name}' exceeds the {limit_mb} MB size limit.",
            )
        chunks.append(chunk)

    contents = b"".join(chunks)
    dest = upload_root / f"{file_id}_{safe_name}"
    dest.write_bytes(contents)
    if created_paths is not None:
        created_paths.append(dest)

    return {
        "fileId": file_id,
        "name": original_name,
        "fileName": original_name,
        "mimeType": upload.content_type or "application/octet-stream",
        "sizeBytes": total_bytes,
        "url": f"{file_route_prefix}/{file_id}",
    }


def _cleanup_created_upload_files(created_paths: list[Path], upload_root: Path | None) -> None:
    """Delete only newly persisted local upload files created by the current failed request."""
    if not created_paths or upload_root is None:
        return
    resolved_root = upload_root.resolve()
    for path in created_paths:
        try:
            target = path.resolve()
            if (
                target.is_file()
                and target.is_relative_to(resolved_root)
                and target.name.startswith("local-")
            ):
                target.unlink()
        except OSError as exc:
            logger.warning(
                "Failed to remove orphan upload file (%s): %s",
                path.name,
                type(exc).__name__,
            )


def _normalize_json_attachment_input(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    entries = raw if isinstance(raw, list) else [raw]
    normalized: list[dict[str, Any]] = []
    for entry in entries:
        if isinstance(entry, str) and entry.strip():
            url = entry.strip()
            normalized.append({"name": url.split("/")[-1] or "Attachment", "url": url})
        elif isinstance(entry, dict):
            normalized.append(entry)
    return normalized


def _build_folder_project_updates(
    folder_report: dict[str, Any],
    existing_project: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Map a verified Google Drive folder report onto existing projects columns
    without modifying the database schema.
    """
    verified_at = utc_now_iso()
    primary_video = (
        folder_report["demo_videos"][0] if folder_report["demo_videos"] else None
    )

    existing_arch = [
        item
        for item in ((existing_project or {}).get("architecture_image") or [])
        if isinstance(item, dict) and item.get("source") != "drive_folder"
    ]
    existing_docs = [
        item
        for item in ((existing_project or {}).get("documentation") or [])
        if isinstance(item, dict) and item.get("source") != "drive_folder"
    ]
    existing_support = [
        item
        for item in ((existing_project or {}).get("supporting_files") or [])
        if isinstance(item, dict)
        and item.get("type") != "drive_folder"
        and item.get("source") != "drive_folder"
    ]

    folder_record = {
        "type": "drive_folder",
        "folderId": folder_report["folder_id"],
        "folderUrl": folder_report["folder_url"],
        "folderName": folder_report["folder_name"],
        "status": "verified",
        "verifiedAt": verified_at,
        "checklist": folder_report["checklist"],
        "discoveredFiles": folder_report["all_files"],
    }

    demo_video_id = (
        primary_video["fileId"]
        if primary_video
        else (existing_project or {}).get("drive_file_id")
    )
    demo_video_url = (
        build_drive_preview_url(primary_video["fileId"])
        if primary_video
        else (existing_project or {}).get("demo_video_url") or folder_report["folder_url"]
    )

    return {
        "demo_video_url": demo_video_url,
        "drive_file_id": demo_video_id,
        "architecture_image": existing_arch + folder_report["architecture_diagrams"],
        "documentation": existing_docs + folder_report["documentation"],
        "supporting_files": (
            [folder_record]
            + existing_support
            + folder_report["presentations"]
            + folder_report["supporting_files"]
        ),
        "_folder_record": folder_record,
    }


@router.get("/domains")
async def get_domains(
    settings: Settings = Depends(get_settings),
) -> dict[str, list[dict[str, Any]]]:
    """Return available project domains for participant registration."""
    if settings.auth_mode.lower() == "supabase":
        adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        return adapter.list_active_domains()
    supabase = get_supabase_client()
    response = supabase.table("domains").select("id, name, description").order("name").execute()
    rows = response.data or []

    return {
        "domains": [
            {
                "id": str(row["id"]),
                "value": str(row["id"]),
                "label": row["name"],
                "name": row["name"],
                "description": row.get("description", ""),
            }
            for row in rows
        ]
    }


@router.get("/team-name-availability")
def check_team_name(
    name: str = Query(min_length=1),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    assert_role(current_user, "participant", "admin")
    available = name_available(get_supabase_client(), name)
    return {"available": available, "message": "" if available else NAME_TAKEN}


@router.post("/demo-video/verify")
async def check_demo_video(
    payload: DemoVideoSubmissionRequest,
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, int]:
    assert_role(current_user, "participant", "admin")
    file_id = extract_google_drive_file_id(payload.demo_video_url)
    return {"sizeBytes": await verify_public_video(file_id)}


@router.post("/registration", status_code=status.HTTP_201_CREATED)
async def submit_registration(
    request: Request,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Save team, team members, and project details (accepting both multipart/form-data
    from the React frontend and application/json payloads).
    Validates Google Drive demo_video_url and extracts drive_file_id.
    """
    content_type = request.headers.get("content-type", "").lower()
    raw_payload: dict[str, Any]
    pending_arch_file: UploadFile | None = None
    pending_doc_file: UploadFile | None = None
    pending_demo_file: UploadFile | None = None
    pending_support_files: list[UploadFile] = []
    uploaded_arch: list[dict[str, Any]] = []
    uploaded_docs: list[dict[str, Any]] = []
    uploaded_support: list[dict[str, Any]] = []
    uploaded_demo_meta: dict[str, Any] | None = None

    if (
        "multipart/form-data" in content_type
        or "application/x-www-form-urlencoded" in content_type
    ):
        form = await request.form()
        reg_raw = form.get("registration")
        if not reg_raw or not isinstance(reg_raw, str):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Multipart registration must include a JSON 'registration' field.",
            )
        try:
            raw_payload = json.loads(reg_raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The 'registration' form field contains invalid JSON.",
            ) from exc

        # Allow demo_video_url / demoVideoUrl as a top-level form field if provided there.
        form_video_url = form.get("demo_video_url") or form.get("demoVideoUrl")
        if isinstance(form_video_url, str) and form_video_url.strip():
            raw_payload.setdefault("project", {})["demo_video_url"] = form_video_url.strip()

        arch_file = form.get("architecture_image")
        if isinstance(arch_file, UploadFile) and arch_file.filename:
            pending_arch_file = arch_file

        doc_file = form.get("documentation")
        if isinstance(doc_file, UploadFile) and doc_file.filename:
            pending_doc_file = doc_file

        demo_file = form.get("demo_video")
        if isinstance(demo_file, UploadFile) and demo_file.filename:
            pending_demo_file = demo_file

        for item in form.getlist("supporting_files"):
            if isinstance(item, UploadFile) and item.filename:
                pending_support_files.append(item)
    else:
        try:
            raw_payload = await request.json()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Request body must be valid JSON or multipart/form-data.",
            ) from exc

    try:
        parsed = RegistrationRequest.model_validate(raw_payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.errors()[0].get("msg", "Invalid registration payload."),
        ) from exc

    authoritative_team_size = assert_team_size_within_limit(
        team_size=parsed.team.team_size,
        additional_members_count=len(parsed.team.members),
        http_status=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )
    assert_role(current_user, "participant", "admin")

    is_supabase_mode = settings.auth_mode.lower() == "supabase"
    file_route_prefix = "/api/participant/files" if is_supabase_mode else "/api/evaluator/files"

    drive_file_id: str | None = None
    demo_video_url = parsed.project.demo_video_url
    if demo_video_url:
        try:
            drive_file_id = extract_google_drive_file_id(demo_video_url)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    supabase_adapter: ParticipantSupabaseAdapter | None = None
    supabase_prereqs: dict[str, Any] | None = None
    if is_supabase_mode:
        # Validate domain, hackathon window, duplicate registration, and member identity
        # BEFORE persisting any multipart upload files to disk.
        supabase_adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        supabase_prereqs = supabase_adapter.validate_registration_prereqs(
            current_user,
            team_name=parsed.team.team_name,
            team_size=authoritative_team_size,
            members=[
                {
                    "name": member.name,
                    "email": str(member.email).lower(),
                    "phone": member.phone,
                }
                for member in parsed.team.members
            ],
            project_title=parsed.project.project_title,
            domain_value=parsed.project.domain,
            problem_statement=parsed.project.problem_statement,
        )

    if is_supabase_mode and uses_hosted_storage(settings):
        if parsed.project.drive_folder_url or pending_demo_file:
            raise HTTPException(422, "Use a direct Google Drive MP4 link and a documentation file.")
        docs = _normalize_json_attachment_input(parsed.project.documentation)
        await check_project_files(
            get_supabase_client(), drive_file_id, docs, uploading_doc=pending_doc_file is not None,
        )
        if pending_doc_file is None:
            docs[0]["name"] = docs[0]["url"].split("/")[-1]
            docs[0].pop("mimeType", None)
            uploaded_docs = docs

    folder_report: dict[str, Any] | None = None
    folder_id: str | None = None
    if parsed.project.drive_folder_url:
        folder_id = extract_google_drive_folder_id(parsed.project.drive_folder_url)
        folder_report = await drive_playback_service.verify_and_list_folder(folder_id)
        if folder_report["missing_required"]:
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                content={
                    "detail": (
                        "Missing required files in Google Drive folder: "
                        + ", ".join(folder_report["missing_required"])
                        + "."
                    ),
                    "missing_files": folder_report["missing_required"],
                    "checklist": folder_report["checklist"],
                    "folder_id": folder_id,
                    "folder_name": folder_report["folder_name"],
                },
            )

    created_upload_paths: list[Path] = []
    upload_root: Path | None = None
    try:
        if is_supabase_mode and uses_hosted_storage(settings) and pending_doc_file is not None:
            uploaded_docs.append(
                await _upload_document_to_supabase_storage(
                    pending_doc_file,
                    file_route_prefix=file_route_prefix,
                )
            )
            pending_doc_file = None

        should_save_demo_file = bool(pending_demo_file and not demo_video_url)
        if (
            pending_arch_file
            or pending_doc_file
            or should_save_demo_file
            or pending_support_files
        ):
            if not settings.allow_local_uploads:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        "Direct file uploads are disabled on this deployment because "
                        "temporary disk storage is not persistent. Please submit Google Drive "
                        "links for your demo video and project files instead."
                    ),
                )
            upload_root = settings.upload_path
            if pending_arch_file:
                uploaded_arch.append(
                    await _persist_uploaded_file(
                        pending_arch_file,
                        upload_root,
                        file_route_prefix=file_route_prefix,
                        max_bytes=MAX_DOCUMENT_UPLOAD_BYTES,
                        created_paths=created_upload_paths,
                    )
                )
            if pending_doc_file:
                uploaded_docs.append(
                    await _persist_uploaded_file(
                        pending_doc_file,
                        upload_root,
                        file_route_prefix=file_route_prefix,
                        max_bytes=MAX_DOCUMENT_UPLOAD_BYTES,
                        created_paths=created_upload_paths,
                    )
                )
            if should_save_demo_file and pending_demo_file is not None:
                uploaded_demo_meta = await _persist_uploaded_file(
                    pending_demo_file,
                    upload_root,
                    file_route_prefix=file_route_prefix,
                    max_bytes=MAX_VIDEO_UPLOAD_BYTES,
                    created_paths=created_upload_paths,
                )
            for item in pending_support_files:
                uploaded_support.append(
                    await _persist_uploaded_file(
                        item,
                        upload_root,
                        file_route_prefix=file_route_prefix,
                        max_bytes=MAX_DOCUMENT_UPLOAD_BYTES,
                        created_paths=created_upload_paths,
                    )
                )

        if not demo_video_url and uploaded_demo_meta:
            drive_file_id = uploaded_demo_meta["fileId"]
            demo_video_url = uploaded_demo_meta["url"]

        arch_json = uploaded_arch or _normalize_json_attachment_input(
            parsed.project.architecture_image
        )
        docs_json = uploaded_docs or _normalize_json_attachment_input(
            parsed.project.documentation
        )
        support_json = uploaded_support or _normalize_json_attachment_input(
            parsed.project.supporting_files
        )

        folder_record: dict[str, Any] | None = None
        if folder_report is not None:
            mapped = _build_folder_project_updates(
                folder_report,
                existing_project={
                    "demo_video_url": demo_video_url,
                    "drive_file_id": drive_file_id,
                    "architecture_image": arch_json,
                    "documentation": docs_json,
                    "supporting_files": support_json,
                },
            )
            demo_video_url = mapped["demo_video_url"]
            drive_file_id = mapped["drive_file_id"]
            arch_json = mapped["architecture_image"]
            docs_json = mapped["documentation"]
            support_json = mapped["supporting_files"]
            folder_record = mapped["_folder_record"]

        if is_supabase_mode and supabase_adapter is not None:
            result = supabase_adapter.register_team_and_project(
                current_user,
                team_name=parsed.team.team_name,
                team_size=authoritative_team_size,
                college_name=parsed.team.college_name,
                department=parsed.team.department,
                leader_phone=parsed.team.leader_phone,
                members=[
                    {
                        "name": member.name,
                        "email": str(member.email).lower(),
                        "phone": member.phone,
                    }
                    for member in parsed.team.members
                ],
                project_title=parsed.project.project_title,
                domain_value=parsed.project.domain,
                problem_statement=parsed.project.problem_statement,
                objectives=parsed.project.objectives,
                technologies=parsed.project.technologies,
                github_url=parsed.project.github_url,
                website_url=parsed.project.website_url or "",
                demo_video_url=demo_video_url,
                drive_file_id=drive_file_id,
                arch_json=arch_json,
                docs_json=docs_json,
                support_json=support_json,
                folder_record=folder_record,
                prefetched_prereqs=supabase_prereqs,
            )
            # Automatically copy the submitted Google Drive MP4 into the organizer folder
            # when Drive OAuth copying is configured. Copy failures NEVER roll back the
            # valid team/project registration — they record copy_status='failed' for safe retry.
            created_project_id = str(result.get("project_id") or "")
            created_team_id = str(result.get("teamId") or "")
            if (
                created_project_id
                and created_team_id
                and demo_video_url
                and drive_file_id
                and "drive.google.com" in demo_video_url.lower()
                and drive_playback_service.is_organizer_copy_configured()
            ):
                copy_lock = _get_demo_video_copy_lock(created_project_id)
                with copy_lock:
                    existing_copy = _existing_verified_copy_for_source(
                        supabase_adapter, created_project_id, drive_file_id
                    )
                    if existing_copy:
                        result["copyStatus"] = "copied"
                        result["copiedToOrganizer"] = True
                        result["copiedFileId"] = str(existing_copy.get("copied_file_id") or "")
                        result["copiedFileUrl"] = str(existing_copy.get("copied_file_url") or "")
                        result["copiedAt"] = existing_copy.get("copied_at")
                    else:
                        try:
                            copied = await drive_playback_service.copy_file_to_organizer_folder(
                                drive_file_id,
                                destination_name=f"demo_{created_team_id[:8]}_{drive_file_id[:8]}",
                            )
                            copy_saved = supabase_adapter.save_demo_video_url(
                                current_user,
                                demo_video_url=demo_video_url,
                                stored_file_id=copied["copiedFileId"],
                                team_id=created_team_id,
                                copied_to_organizer=True,
                                copied_file_id=copied["copiedFileId"],
                                copied_file_name=copied.get("copiedFileName"),
                                copied_file_url=copied["copiedFileUrl"],
                                organizer_folder_id=str(copied.get("organizerFolderId") or ""),
                                copied_at=copied.get("copiedAt"),
                            )
                            result["copyStatus"] = "copied"
                            result["copiedToOrganizer"] = True
                            result["copiedFileId"] = copy_saved.get("copiedFileId", "")
                            result["copiedFileUrl"] = copy_saved.get("copiedFileUrl", "")
                            result["organizerFolderId"] = copy_saved.get("organizerFolderId", "")
                            result["copiedAt"] = copy_saved.get("copiedAt")
                        except Exception as copy_exc:
                            try:
                                supabase_adapter.record_demo_video_copy_failure(
                                    current_user,
                                    team_id=created_team_id,
                                    demo_video_url=demo_video_url,
                                )
                            except Exception as record_exc:
                                logger.warning(
                                    "Failed to record registration demo-video copy failure for team %s: %s",
                                    created_team_id,
                                    type(record_exc).__name__,
                                )
                            detail = (
                                str(copy_exc.detail)
                                if isinstance(copy_exc, HTTPException) and copy_exc.detail
                                else "Google Drive organizer copy failed. Retry from your Dashboard."
                            )
                            result["copyStatus"] = "failed"
                            result["copiedToOrganizer"] = False
                            result["demoVideoCopyError"] = detail
            return result

        domain_row = _resolve_domain(parsed.project.domain)
        leader_id = _resolve_leader_id(current_user)

        supabase = get_supabase_client()
        reg_code = f"REG-2026-{secrets.token_hex(2).upper()}"
        with leader_registration_lock(leader_id):
            existing_team_res = (
                supabase.table("teams")
                .select("id")
                .eq("leader_id", leader_id)
                .limit(1)
                .execute()
            )
            if existing_team_res.data:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="You have already registered a team.",
                )

            require_available_name(supabase, parsed.team.team_name)
            team_insert = (
                supabase.table("teams")
                .insert(
                    {
                        **named_team(parsed.team.team_name),
                        "leader_id": leader_id,
                        "domain_id": str(domain_row["id"]),
                        "stage_status": "pending",
                        "team_size": authoritative_team_size,
                        "college_name": parsed.team.college_name,
                        "department": parsed.team.department,
                        "leader_name": parsed.team.leader_name,
                        "leader_email": str(parsed.team.leader_email).lower(),
                        "leader_phone": parsed.team.leader_phone,
                        "registration_code": reg_code,
                    }
                )
                .execute()
            )
            team_rows = team_insert.data or []
            if not team_rows:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to save team record.",
                )

            team_row = team_rows[0]
            team_id = str(team_row["id"])

            try:
                with team_mutation_lock(team_id):
                    if parsed.team.members:
                        member_payloads = [
                            {
                                "team_id": team_id,
                                "name": member.name,
                                "email": str(member.email).lower(),
                                "phone": member.phone,
                            }
                            for member in parsed.team.members
                        ]
                        supabase.table("team_members").insert(member_payloads).execute()

                        after_members = (
                            supabase.table("team_members")
                            .select("id")
                            .eq("team_id", team_id)
                            .execute()
                            .data
                            or []
                        )
                        if len(after_members) > MAX_ADDITIONAL_TEAM_MEMBERS:
                            raise HTTPException(
                                status_code=status.HTTP_409_CONFLICT,
                                detail=TEAM_FULL_ERROR_MESSAGE,
                            )

                project_insert = (
                    supabase.table("projects")
                    .insert(
                        {
                            "team_id": team_id,
                            "project_title": parsed.project.project_title,
                            "problem_statement": parsed.project.problem_statement,
                            "objectives": parsed.project.objectives,
                            "technologies": parsed.project.technologies,
                            "github_url": parsed.project.github_url,
                            "demo_video_url": demo_video_url,
                            "drive_file_id": drive_file_id,
                            "architecture_image": arch_json,
                            "documentation": docs_json,
                            "supporting_files": support_json,
                        }
                    )
                    .execute()
                )
                project_rows = project_insert.data or []
                if not project_rows:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Failed to save project record.",
                    )
            except Exception:
                try:
                    supabase.table("teams").delete().eq("id", team_id).execute()
                except Exception:
                    pass
                raise

        return {
            "message": "Team and project registration submitted successfully.",
            "teamId": team_id,
            "team_id": team_id,
            "team_size": authoritative_team_size,
            "teamSize": str(authoritative_team_size),
            "registration_code": reg_code,
            "project_id": str(project_rows[0]["id"]),
            "demo_video_url": demo_video_url,
            "drive_file_id": drive_file_id,
            "stage_status": team_row.get("stage_status", "pending"),
        }
    except Exception as exc:
        _cleanup_created_upload_files(created_upload_paths, upload_root)
        if name_conflict(exc):
            raise HTTPException(409, NAME_TAKEN) from exc
        raise


def _is_invitation_expired(invitation_row: dict[str, Any]) -> bool:
    raw_expiry = invitation_row.get("expires_at") or invitation_row.get("expiresAt")
    if not raw_expiry:
        return False
    try:
        parsed_dt = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
    except ValueError:
        return False
    if parsed_dt.tzinfo is None:
        parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
    return parsed_dt <= datetime.now(timezone.utc)


def _fetch_invitation_row(supabase: Any, invitation_id: str) -> dict[str, Any]:
    try:
        res = (
            supabase.table("team_invitations")
            .select("*")
            .eq("id", invitation_id)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Team invitations table is not configured yet. "
                "Verify `team_invitations` schema before enabling invitation acceptance."
            ),
        ) from exc

    rows = res.data or []
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team invitation not found.",
        )
    return rows[0]


def _accept_team_invitation_locked(
    supabase: Any,
    settings: Settings,
    invitation_id: str,
    current_user: dict[str, Any],
    *,
    expected_team_id: str | None = None,
) -> dict[str, Any]:
    """
    Accept a pending team invitation atomically under deterministic lock order
    (invitation lock -> team lock) with post-insert rollback safety.

    Cross-worker/direct-client guarantees additionally require the PostgreSQL
    trigger/RPC draft in `app/repositories/draft_team_size_limit.sql`.
    """
    if settings.auth_mode.lower() == "supabase":
        adapter = ParticipantSupabaseAdapter(TeammateDatabase(supabase))
        return adapter.accept_invitation(
            current_user,
            str(invitation_id or "").strip(),
            expected_team_id=expected_team_id,
        )

    cleaned_inv_id = str(invitation_id or "").strip()
    if not cleaned_inv_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team invitation not found.",
        )

    with invitation_mutation_lock(cleaned_inv_id):
        inv_preview = _fetch_invitation_row(supabase, cleaned_inv_id)
        target_team_id = str(inv_preview.get("team_id") or "").strip()
        if not target_team_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Invitation is missing its target team reference.",
            )
        if expected_team_id and target_team_id != str(expected_team_id).strip():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invitation does not belong to the requested team.",
            )

        with team_mutation_lock(target_team_id):
            invitation = _fetch_invitation_row(supabase, cleaned_inv_id)
            if str(invitation.get("team_id") or "").strip() != target_team_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Invitation target team changed concurrently; please retry.",
                )

            team_res = (
                supabase.table("teams")
                .select("*")
                .eq("id", target_team_id)
                .limit(1)
                .execute()
            )
            if not team_res.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target team not found.",
                )
            team_row = team_res.data[0]

            is_locked, lock_reason = _get_evaluation_lock_state(supabase, target_team_id)
            if is_locked:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=lock_reason,
                )

            existing_members = (
                supabase.table("team_members")
                .select("*")
                .eq("team_id", target_team_id)
                .execute()
                .data
                or []
            )
            assert_can_accept_team_invitation(
                current_user,
                invitation_status=str(invitation.get("status") or ""),
                invited_user_id=invitation.get("invited_user_id"),
                invited_email=invitation.get("invited_email"),
                is_expired=_is_invitation_expired(invitation),
                current_total_members=1 + len(existing_members),
                leader_id=str(team_row.get("leader_id") or ""),
                leader_email=str(team_row.get("leader_email") or ""),
                existing_member_user_ids=[
                    str(m.get("user_id") or "")
                    for m in existing_members
                    if m.get("user_id")
                ],
                existing_member_emails=[
                    str(m.get("email") or "") for m in existing_members if m.get("email")
                ],
            )

            is_admin_user = str(current_user.get("role") or "").lower() == "admin"
            member_email = str(
                (invitation.get("invited_email") if is_admin_user else None)
                or current_user.get("email")
                or invitation.get("invited_email")
                or ""
            ).strip().lower()
            member_name = str(
                (invitation.get("invited_name") if is_admin_user else None)
                or current_user.get("full_name")
                or invitation.get("invited_name")
                or member_email
            ).strip()
            member_phone = str(
                (invitation.get("invited_phone") if is_admin_user else None)
                or invitation.get("invited_phone")
                or ""
            ).strip()

            inserted_res = (
                supabase.table("team_members")
                .insert(
                    {
                        "team_id": target_team_id,
                        "name": member_name,
                        "email": member_email,
                        "phone": member_phone,
                    }
                )
                .execute()
            )
            inserted_rows = inserted_res.data or []
            if not inserted_rows:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to add participant to the team.",
                )
            inserted_member = inserted_rows[0]
            inserted_id = inserted_member.get("id")

            # Post-insert verification + compensating rollback if team exceeded 2 participants.
            after_members = (
                supabase.table("team_members")
                .select("id")
                .eq("team_id", target_team_id)
                .execute()
                .data
                or []
            )
            if len(after_members) > MAX_ADDITIONAL_TEAM_MEMBERS:
                if inserted_id:
                    supabase.table("team_members").delete().eq("id", inserted_id).execute()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=TEAM_FULL_ERROR_MESSAGE,
                )

            new_team_size = 1 + len(after_members)
            try:
                supabase.table("team_invitations").update(
                    {
                        "status": "accepted",
                        "accepted_at": utc_now_iso(),
                    }
                ).eq("id", cleaned_inv_id).execute()
            except Exception:
                if inserted_id:
                    try:
                        supabase.table("team_members").delete().eq("id", inserted_id).execute()
                    except Exception:
                        pass
                raise

            supabase.table("teams").update({"team_size": new_team_size}).eq(
                "id", target_team_id
            ).execute()

            return {
                "message": "Team invitation accepted successfully.",
                "invitationId": cleaned_inv_id,
                "invitation_id": cleaned_inv_id,
                "teamId": target_team_id,
                "team_id": target_team_id,
                "teamSize": str(new_team_size),
                "team_size": new_team_size,
                "status": "accepted",
                "member": {
                    "id": str(inserted_id or ""),
                    "name": member_name,
                    "email": member_email,
                    "phone": member_phone,
                },
            }


@router.post("/teams/{team_id}/members", status_code=status.HTTP_201_CREATED)
def add_team_member(
    team_id: str,
    payload: TeamMemberInput,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Allow the authenticated team leader (or admin) to add a second member to a
    solo team, strictly enforcing the maximum of 2 participants including leader.
    """
    assert_role(current_user, "participant", "admin")
    if not _is_uuid(team_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found.",
        )
    if settings.auth_mode.lower() == "supabase":
        adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        return adapter.add_member_by_email(
            current_user,
            team_id,
            name=payload.name,
            email=str(payload.email),
            phone=payload.phone,
        )

    supabase = get_supabase_client()
    with team_mutation_lock(team_id):
        team_res = (
            supabase.table("teams").select("*").eq("id", team_id).limit(1).execute()
        )
        if not team_res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )
        team_row = team_res.data[0]
        if (
            str(current_user.get("role") or "").lower() == "participant"
            and str(team_row.get("leader_id")) != str(current_user["id"])
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the team leader or an admin can add members to this team.",
            )

        is_locked, lock_reason = _get_evaluation_lock_state(supabase, team_id)
        if is_locked:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=lock_reason,
            )

        existing_members = (
            supabase.table("team_members")
            .select("*")
            .eq("team_id", team_id)
            .execute()
            .data
            or []
        )
        candidate_email = str(payload.email).strip().lower()
        assert_can_add_team_member(
            current_member_count_excluding_leader=len(existing_members),
            leader_id=str(team_row.get("leader_id") or ""),
            leader_email=str(team_row.get("leader_email") or ""),
            candidate_email=candidate_email,
            existing_member_emails=[
                str(m.get("email") or "") for m in existing_members if m.get("email")
            ],
        )

        inserted_res = (
            supabase.table("team_members")
            .insert(
                {
                    "team_id": team_id,
                    "name": payload.name,
                    "email": candidate_email,
                    "phone": payload.phone,
                }
            )
            .execute()
        )
        inserted_rows = inserted_res.data or []
        if not inserted_rows:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to save team member.",
            )
        inserted_member = inserted_rows[0]
        inserted_id = inserted_member.get("id")

        after_members = (
            supabase.table("team_members")
            .select("id")
            .eq("team_id", team_id)
            .execute()
            .data
            or []
        )
        if len(after_members) > MAX_ADDITIONAL_TEAM_MEMBERS:
            if inserted_id:
                supabase.table("team_members").delete().eq("id", inserted_id).execute()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=TEAM_FULL_ERROR_MESSAGE,
            )

        new_team_size = 1 + len(after_members)
        supabase.table("teams").update({"team_size": new_team_size}).eq("id", team_id).execute()

        return {
            "message": "Team member added successfully.",
            "teamId": team_id,
            "team_id": team_id,
            "teamSize": str(new_team_size),
            "team_size": new_team_size,
            "member": {
                "id": str(inserted_id or ""),
                "name": payload.name,
                "email": candidate_email,
                "phone": payload.phone,
            },
        }


@router.post("/teams/{team_id}/join")
def join_team(
    team_id: str,
    payload: TeamJoinRequest,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Allow an invited participant (or admin) to join a team using a valid pending
    invitation ID, enforcing the strict maximum of 2 participants per team.
    """
    if not _is_uuid(team_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Team not found.",
        )
    supabase = get_supabase_client()
    return _accept_team_invitation_locked(
        supabase,
        settings,
        payload.invitation_id,
        current_user,
        expected_team_id=team_id,
    )


@router.post("/invitations/{invitation_id}/accept")
def accept_team_invitation(
    invitation_id: str,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Accept a pending team invitation, preventing unauthorized acceptance,
    duplicate membership, and simultaneous acceptances from exceeding 2 participants.
    """
    supabase = get_supabase_client()
    return _accept_team_invitation_locked(
        supabase,
        settings,
        invitation_id,
        current_user,
        expected_team_id=None,
    )


def _resolve_owned_team_and_project(
    supabase: Any,
    team_id: str | None,
    current_user: dict[str, Any],
    *,
    forbidden_detail: str,
    missing_team_detail: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    team_row: dict[str, Any] | None = None

    if team_id:
        if not _is_uuid(team_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )
        team_res = (
            supabase.table("teams").select("*").eq("id", team_id).limit(1).execute()
        )
        if not team_res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )
        team_row = team_res.data[0]
        if (
            current_user.get("role") == "participant"
            and str(team_row.get("leader_id")) != str(current_user["id"])
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=forbidden_detail,
            )
    else:
        team_res = (
            supabase.table("teams")
            .select("*")
            .eq("leader_id", str(current_user["id"]))
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if team_res.data:
            team_row = team_res.data[0]

    if not team_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=missing_team_detail,
        )

    tid = str(team_row["id"])
    proj_res = supabase.table("projects").select("*").eq("team_id", tid).limit(1).execute()
    if not proj_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No project submission record exists for this team yet.",
        )
    return team_row, proj_res.data[0]


def _get_evaluation_lock_state(supabase: Any, team_id: str) -> tuple[bool, str]:
    eval_res = (
        supabase.table("evaluations")
        .select("status")
        .eq("team_id", team_id)
        .limit(1)
        .execute()
    )
    eval_status = (
        str(eval_res.data[0].get("status") or "").lower()
        if eval_res.data
        else ""
    )
    if eval_status == "finalized":
        return (
            True,
            "Evaluation is finalized. Demo video submission is locked and cannot be modified.",
        )
    if eval_status == "correction_requested":
        return (
            True,
            "Evaluation is locked pending admin approval for a correction request. "
            "Demo video submission cannot be modified.",
        )
    return False, ""


@router.post("/demo-video")
async def submit_demo_video(
    payload: DemoVideoSubmissionRequest,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Validate and save an individual Google Drive demo video file URL for the
    authenticated participant's own team project.

    Does NOT require a Google Cloud billing upgrade or Google Service Account,
    and does NOT claim the video is publicly accessible or verified.
    Respects existing evaluation finalization and correction-request locks.
    """
    assert_role(current_user, "participant", "admin")
    if settings.auth_mode.lower() == "supabase":
        adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        # Enforce team ownership, project existence, and evaluation locks BEFORE any Drive API call.
        verified_team_id, verified_project_id = adapter.require_writable_demo_video_target(
            current_user, team_id=payload.team_id
        )
        source_video_url = payload.demo_video_url.strip()
        try:
            source_file_id = extract_google_drive_file_id(source_video_url)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        adapter.check_video_edit(
            verified_project_id, source_video_url,
            copy_retry=drive_playback_service.is_organizer_copy_configured(),
        )
        if uses_hosted_storage(settings):
            await verify_public_video(source_file_id)
        stored_file_id = source_file_id
        copied_to_org = False
        copied_file_id: str | None = None
        copied_file_name: str | None = None
        copied_file_url = ""
        organizer_folder_id = ""
        copied_at: str | None = None
        if drive_playback_service.is_organizer_copy_configured():
            copy_lock = _get_demo_video_copy_lock(verified_project_id)
            with copy_lock:
                existing_copy = _existing_verified_copy_for_source(
                    adapter, verified_project_id, source_file_id
                )
                if existing_copy:
                    existing_copied_id = str(existing_copy.get("copied_file_id") or "")
                    existing_copied_url = str(existing_copy.get("copied_file_url") or "")
                    existing_copied_name = str(existing_copy.get("copied_file_name") or "")
                    existing_copied_at = existing_copy.get("copied_at")
                    org_folder = drive_playback_service.get_organizer_folder_id()
                    return {
                        "message": "Demo video is already verified and copied into the organizer Google Drive folder.",
                        "teamId": verified_team_id,
                        "team_id": verified_team_id,
                        "projectId": verified_project_id,
                        "demoVideoUrl": source_video_url,
                        "demo_video_url": source_video_url,
                        "sourceVideoUrl": source_video_url,
                        "driveFileId": existing_copied_id,
                        "drive_file_id": existing_copied_id,
                        "copiedFileId": existing_copied_id,
                        "copiedFileUrl": existing_copied_url,
                        "organizerFolderId": org_folder,
                        "organizerVideoCopy": {
                            "type": "organizer_video_copy",
                            "fileId": existing_copied_id,
                            "copiedFileId": existing_copied_id,
                            "copiedFileName": existing_copied_name,
                            "copiedFileUrl": existing_copied_url,
                            "sourceVideoUrl": source_video_url,
                            "organizerFolderId": org_folder,
                            "copyStatus": "copied",
                            "copiedAt": existing_copied_at,
                        },
                        "copiedAt": existing_copied_at,
                        "copiedToOrganizer": True,
                        "previewUrl": build_drive_preview_url(existing_copied_id),
                        "status": "copied",
                        "copyStatus": "copied",
                        "accessVerified": True,
                        "accessibilityNote": "Video verified and copied into the organizer Google Drive folder.",
                        "duplicateSkipped": True,
                    }
                try:
                    copied = await drive_playback_service.copy_file_to_organizer_folder(
                        source_file_id,
                        destination_name=f"demo_{verified_team_id[:8]}_{source_file_id[:8]}",
                    )
                except Exception:
                    try:
                        adapter.record_demo_video_copy_failure(
                            current_user,
                            team_id=verified_team_id,
                            demo_video_url=source_video_url,
                        )
                    except Exception as record_exc:
                        logger.warning(
                            "Failed to record demo-video copy failure status for team %s: %s",
                            verified_team_id,
                            type(record_exc).__name__,
                        )
                    raise
                stored_file_id = copied["copiedFileId"]
                copied_to_org = True
                copied_file_id = copied["copiedFileId"]
                copied_file_name = copied.get("copiedFileName")
                copied_file_url = copied["copiedFileUrl"]
                organizer_folder_id = str(copied.get("organizerFolderId") or "")
                copied_at = copied.get("copiedAt")
                return adapter.save_demo_video_url(
                    current_user,
                    demo_video_url=source_video_url,
                    stored_file_id=stored_file_id,
                    team_id=verified_team_id,
                    copied_to_organizer=copied_to_org,
                    copied_file_id=copied_file_id,
                    copied_file_name=copied_file_name,
                    copied_file_url=copied_file_url,
                    organizer_folder_id=organizer_folder_id,
                    copied_at=copied_at,
                )
        return adapter.save_demo_video_url(
            current_user,
            demo_video_url=source_video_url,
            stored_file_id=stored_file_id,
            team_id=verified_team_id,
            copied_to_organizer=copied_to_org,
            copied_file_id=copied_file_id,
            copied_file_name=copied_file_name,
            copied_file_url=copied_file_url,
            organizer_folder_id=organizer_folder_id,
            copied_at=copied_at,
        )
    supabase = get_supabase_client()
    team_row, existing_project = _resolve_owned_team_and_project(
        supabase,
        payload.team_id,
        current_user,
        forbidden_detail="You cannot submit or modify another team's demo video URL.",
        missing_team_detail=(
            "Complete team and project registration before submitting a demo video URL."
        ),
    )
    tid = str(team_row["id"])

    is_locked, lock_reason = _get_evaluation_lock_state(supabase, tid)
    if is_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=lock_reason,
        )

    source_video_url = payload.demo_video_url.strip()
    try:
        source_file_id = extract_google_drive_file_id(source_video_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    previous_copy = extract_organizer_video_copy_record(existing_project)
    previous_copied_id = (
        str(previous_copy.get("copiedFileId") or "") if previous_copy else ""
    )

    if not drive_playback_service.is_organizer_copy_configured():
        updates = {
            "demo_video_url": source_video_url,
            "drive_file_id": source_file_id,
        }
        supabase.table("projects").update(updates).eq("id", existing_project["id"]).execute()
        updated_project = {**existing_project, **updates}
        preview_url = build_drive_preview_url(source_file_id)

        return {
            "message": "Google Drive demo video URL saved successfully.",
            "teamId": tid,
            "team_id": tid,
            "projectId": str(existing_project["id"]),
            "demoVideoUrl": source_video_url,
            "demo_video_url": source_video_url,
            "sourceVideoUrl": source_video_url,
            "driveFileId": source_file_id,
            "drive_file_id": source_file_id,
            "copiedFileId": "",
            "copiedFileUrl": "",
            "organizerFolderId": drive_playback_service.get_organizer_folder_id(),
            "previewUrl": preview_url,
            "status": "submitted",
            "copyStatus": "not_configured",
            "copiedToOrganizer": False,
            "accessVerified": False,
            "accessibilityNote": (
                "Link saved. Check that anyone with the link can view the video."
            ),
            "evaluationLocked": False,
            "demoVideo": serialize_demo_video(
                updated_project, file_route_prefix="/api/participant/files"
            ),
            "updatedAt": utc_now_iso(),
        }

    team_label = str(team_row.get("team_name") or "Team").strip()
    proj_label = str(existing_project.get("project_title") or "demo").strip()
    destination_name = f"{team_label}_{tid[:8]}_{proj_label}-demo"

    copied = await drive_playback_service.copy_file_to_organizer_folder(
        source_file_id,
        destination_name=destination_name,
    )

    copy_record = {
        "type": "organizer_video_copy",
        "fileId": copied["copiedFileId"],
        "copiedFileId": copied["copiedFileId"],
        "copiedFileName": copied["copiedFileName"],
        "copiedFileUrl": copied["copiedFileUrl"],
        "sourceFileId": source_file_id,
        "sourceVideoUrl": source_video_url,
        "organizerFolderId": copied["organizerFolderId"],
        "mimeType": copied["mimeType"],
        "sizeBytes": copied["sizeBytes"],
        "copyStatus": "copied",
        "copiedAt": copied["copiedAt"],
    }

    existing_support = existing_project.get("supporting_files") or []
    support_list = (
        list(existing_support) if isinstance(existing_support, list) else [existing_support]
    )
    filtered_support = [
        entry
        for entry in support_list
        if not (isinstance(entry, dict) and entry.get("type") == "organizer_video_copy")
    ]
    filtered_support.append(copy_record)

    updates = {
        "demo_video_url": source_video_url,
        "drive_file_id": copied["copiedFileId"],
        "supporting_files": filtered_support,
    }
    supabase.table("projects").update(updates).eq("id", existing_project["id"]).execute()

    # Best-effort cleanup of the team's previous organizer copy (never touches source file).
    if (
        previous_copied_id
        and previous_copied_id != copied["copiedFileId"]
        and previous_copied_id != source_file_id
    ):
        await drive_playback_service.trash_copied_file(previous_copied_id)

    updated_project = {**existing_project, **updates}

    return {
        "message": "Demo video verified and copied into the organizer Google Drive folder.",
        "teamId": tid,
        "team_id": tid,
        "projectId": str(existing_project["id"]),
        "demoVideoUrl": source_video_url,
        "demo_video_url": source_video_url,
        "sourceVideoUrl": source_video_url,
        "driveFileId": copied["copiedFileId"],
        "drive_file_id": copied["copiedFileId"],
        "copiedFileId": copied["copiedFileId"],
        "copiedFileUrl": copied["copiedFileUrl"],
        "organizerFolderId": copied["organizerFolderId"],
        "previewUrl": copied["copiedPreviewUrl"],
        "status": "copied",
        "copyStatus": "copied",
        "copiedToOrganizer": True,
        "accessVerified": True,
        "accessibilityNote": (
            "Video verified and copied into the organizer Google Drive folder."
        ),
        "evaluationLocked": False,
        "organizerVideoCopy": copy_record,
        "demoVideo": serialize_demo_video(
            updated_project, file_route_prefix="/api/participant/files"
        ),
        "updatedAt": copied["copiedAt"],
    }


@router.post("/drive-folder")
async def submit_drive_folder(
    payload: DriveFolderSubmissionRequest,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> Any:
    """
    Validate, verify Drive accessibility, check required folder contents, and
    associate a Google Drive folder URL with the authenticated participant's team.
    """
    assert_role(current_user, "participant", "admin")
    assert_supabase_schema_ready(
        settings,
        feature="Google Drive folder submission",
        unconfirmed_tables=(
            "participants",
            "project_links",
            "project_documents",
            "evaluator_assignments",
        ),
    )
    supabase = get_supabase_client()
    team_row, existing_project = _resolve_owned_team_and_project(
        supabase,
        payload.team_id,
        current_user,
        forbidden_detail="You cannot submit or modify another team's Google Drive folder.",
        missing_team_detail=(
            "Complete team and project registration before submitting a Google Drive folder."
        ),
    )
    tid = str(team_row["id"])
    is_locked, lock_reason = _get_evaluation_lock_state(supabase, tid)
    if is_locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=lock_reason,
        )

    folder_id = extract_google_drive_folder_id(payload.folder_url)
    folder_report = await drive_playback_service.verify_and_list_folder(folder_id)

    if folder_report["missing_required"]:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": (
                    "Missing required files in Google Drive folder: "
                    + ", ".join(folder_report["missing_required"])
                    + "."
                ),
                "missing_files": folder_report["missing_required"],
                "checklist": folder_report["checklist"],
                "folder_id": folder_id,
                "folder_name": folder_report["folder_name"],
            },
        )

    updates = _build_folder_project_updates(folder_report, existing_project=existing_project)
    folder_record = updates.pop("_folder_record")
    supabase.table("projects").update(updates).eq("id", existing_project["id"]).execute()

    return {
        "message": "Google Drive folder verified and linked to your team project.",
        "teamId": tid,
        "team_id": tid,
        "folderId": folder_id,
        "folderUrl": folder_record["folderUrl"],
        "folderName": folder_record["folderName"],
        "status": "verified",
        "verifiedAt": folder_record["verifiedAt"],
        "checklist": folder_record["checklist"],
        "files": folder_record["discoveredFiles"],
    }


@router.get("/dashboard")
async def get_participant_dashboard(
    team_id: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """Return the participant team, project, and submission stage statuses."""
    assert_role(current_user, "participant", "admin")
    if settings.auth_mode.lower() == "supabase":
        adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        return adapter.get_dashboard(current_user, team_id=team_id)
    supabase = get_supabase_client()
    team_row: dict[str, Any] | None = None

    if team_id:
        if not _is_uuid(team_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )
        res = supabase.table("teams").select("*").eq("id", team_id).limit(1).execute()
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Team not found.",
            )
        team_row = res.data[0]
        if (
            current_user
            and current_user.get("role") == "participant"
            and str(team_row.get("leader_id")) != str(current_user["id"])
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this team's dashboard.",
            )
    elif current_user:
        res = (
            supabase.table("teams")
            .select("*")
            .eq("leader_id", str(current_user["id"]))
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if res.data:
            team_row = res.data[0]

    if not team_row:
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

    tid = str(team_row["id"])
    members_res = supabase.table("team_members").select("*").eq("team_id", tid).execute()
    project_res = supabase.table("projects").select("*").eq("team_id", tid).limit(1).execute()
    eval_res = supabase.table("evaluations").select("*").eq("team_id", tid).limit(1).execute()
    rank_res = supabase.table("rankings").select("*").eq("team_id", tid).limit(1).execute()
    domain_res = (
        supabase.table("domains")
        .select("id, name")
        .eq("id", team_row["domain_id"])
        .limit(1)
        .execute()
    )

    members = members_res.data or []
    project_row = project_res.data[0] if project_res.data else None
    eval_row = eval_res.data[0] if eval_res.data else None
    rank_row = rank_res.data[0] if rank_res.data else None
    domain_name = domain_res.data[0]["name"] if domain_res.data else ""

    eval_status = eval_row.get("status") if eval_row else None
    level1_stage = (
        "completed"
        if eval_status == "finalized"
        else "in_progress"
        if eval_status in {"draft", "correction_requested"}
        else "pending"
    )
    level2_stage = (
        "completed"
        if rank_row and rank_row.get("submitted_to_admin")
        else "in_progress"
        if rank_row
        else "pending"
    )

    notifications: list[dict[str, Any]] = []
    if project_row:
        notifications.append(
            {
                "id": f"sub-{tid}",
                "category": "Submission",
                "title": "Project submission recorded",
                "message": f"Project '{project_row['project_title']}' is registered for evaluation.",
                "createdAt": project_row.get("created_at"),
            }
        )
    if eval_status == "finalized":
        notifications.append(
            {
                "id": f"eval-{tid}",
                "category": "Evaluation",
                "title": "Level 1 evaluation completed",
                "message": "Technical evaluation for your submission has been finalized.",
                "createdAt": eval_row.get("updated_at"),
            }
        )

    demo_video = serialize_demo_video(
        project_row, file_route_prefix="/api/participant/files"
    )
    folder_record = extract_drive_folder_record(project_row)
    copy_record = extract_organizer_video_copy_record(project_row)
    is_copied = bool(copy_record and copy_record.get("copyStatus") == "copied")
    share_email = drive_playback_service.get_share_target_email()
    demo_video_locked = eval_status in {"finalized", "correction_requested"}
    demo_video_lock_reason = (
        "Evaluation is finalized. Demo video URL cannot be modified after finalization."
        if eval_status == "finalized"
        else "Evaluation is locked pending admin approval for a correction request. "
        "Demo video URL cannot be modified while locked."
        if eval_status == "correction_requested"
        else ""
    )
    has_demo_video = bool(
        project_row
        and (project_row.get("demo_video_url") or project_row.get("drive_file_id"))
    )

    return {
        "teamId": tid,
        "team_id": tid,
        "stage_status": team_row.get("stage_status", "pending"),
        "driveShareEmail": share_email,
        "organizerCopyConfigured": drive_playback_service.is_organizer_copy_configured(),
        "demoVideoLocked": demo_video_locked,
        "demoVideoLockReason": demo_video_lock_reason,
        "demoVideoSubmissionStatus": (
            "copied" if is_copied else ("submitted" if has_demo_video else "pending")
        ),
        "demoVideoCopiedToOrganizer": is_copied,
        "demoVideoAccessVerified": demo_video.get("accessVerified") if demo_video else None,
        "team": {
            "teamId": tid,
            "teamName": team_row.get("team_name", ""),
            "teamSize": str(team_row.get("team_size", len(members) + 1)),
            "collegeName": team_row.get("college_name", ""),
            "department": team_row.get("department", ""),
            "leaderName": team_row.get("leader_name", ""),
            "leaderEmail": team_row.get("leader_email", ""),
            "leaderPhone": team_row.get("leader_phone", ""),
            "members": [
                {
                    "name": m.get("name", ""),
                    "email": m.get("email", ""),
                    "phone": m.get("phone", ""),
                }
                for m in members
            ],
        },
        "project": (
            {
                "projectTitle": project_row.get("project_title", ""),
                "domain": domain_name,
                "problemStatement": project_row.get("problem_statement", ""),
                "objectives": project_row.get("objectives", ""),
                "technologies": project_row.get("technologies", ""),
                "githubUrl": project_row.get("github_url", ""),
                "demo_video_url": project_row.get("demo_video_url"),
                "drive_file_id": project_row.get("drive_file_id"),
                "sourceVideoUrl": project_row.get("demo_video_url"),
                "copiedFileUrl": copy_record.get("copiedFileUrl") if is_copied else None,
                "organizerVideoCopy": copy_record,
                "copyStatus": demo_video.get("copyStatus") if demo_video else "none",
                "copiedToOrganizer": is_copied,
                "driveFolderUrl": folder_record.get("folderUrl") if folder_record else None,
                "driveFolderId": folder_record.get("folderId") if folder_record else None,
                "driveFolder": folder_record,
                "demoVideo": demo_video,
                "architectureImage": serialize_attachment_list(
                    project_row.get("architecture_image"),
                    file_route_prefix="/api/participant/files",
                ),
                "documentation": serialize_attachment_list(
                    project_row.get("documentation"),
                    file_route_prefix="/api/participant/files",
                ),
                "supportingFiles": serialize_attachment_list(
                    project_row.get("supporting_files"),
                    file_route_prefix="/api/participant/files",
                ),
            }
            if project_row
            else None
        ),
        "statuses": {
            "teamRegistration": "completed",
            "projectSubmission": "completed" if project_row else "pending",
            "level1Evaluation": level1_stage,
            "level2Ranking": level2_stage,
            "finalResults": "pending",
        },
        "notifications": notifications,
    }


@router.get("/results")
async def get_participant_results(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Return officially published results for participants.
    Never exposes provisional, pending, approved-but-unpublished, or rejected rankings.
    """
    assert_role(current_user, "participant", "admin")
    if settings.auth_mode.lower() != "supabase":
        return {
            "published": False,
            "publishedAt": None,
            "message": "Results have not yet been officially announced. Please wait for the organizers.",
            "results": [],
        }
    adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return adapter.get_published_results()


@router.post("/submit")
async def submit_participant_project(
    payload: dict[str, Any] | None = None,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> dict[str, Any]:
    """
    Validate all required persisted fields and finalize the authenticated
    participant's existing project submission (`draft` -> `submitted`).
    """
    assert_role(current_user, "participant", "admin")
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Final project submission is temporarily unavailable. Please try again later.",
        )
    team_id = None
    if isinstance(payload, dict):
        raw_tid = payload.get("team_id") or payload.get("teamId")
        if raw_tid:
            team_id = str(raw_tid).strip()
    adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
    return await adapter.submit_final_project(current_user, team_id=team_id, settings=settings)


@router.get("/files/{file_id}")
async def get_participant_authorized_file(
    file_id: str,
    team_id: str | None = Query(default=None),
    mode: str | None = Query(default=None, pattern="^(stream|preview)$"),
    range_header: str | None = Header(default=None, alias="Range"),
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant", "admin")),
) -> Any:
    """
    Authenticated file/video endpoint scoped to the participant's own team project.
    Never exposes evaluator routes or other teams' files.
    """
    assert_role(current_user, "participant", "admin")
    if not valid_project_file_id(file_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested file was not found.",
        )
    if settings.auth_mode.lower() == "supabase":
        adapter = ParticipantSupabaseAdapter(TeammateDatabase(get_supabase_client()))
        authorized_project = adapter.find_authorized_project_for_file(
            current_user, file_id, team_id=team_id
        )
        return await serve_authorized_project_file(
            file_id,
            matched_project=authorized_project,
            settings=settings,
            range_header=range_header,
            mode=mode,
        )

    supabase = get_supabase_client()
    query = supabase.table("projects").select(
        "id, team_id, drive_file_id, demo_video_url, architecture_image, documentation, supporting_files"
    )
    if team_id:
        query = query.eq("team_id", team_id)

    projects_res = query.execute()
    matching_projects = [
        proj for proj in (projects_res.data or []) if project_contains_file(proj, file_id)
    ]
    if not matching_projects:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested file ID does not belong to any registered project.",
        )

    is_participant = current_user.get("role") == "participant"
    authorized_project: dict[str, Any] | None = None
    found_existing_team = False

    for proj in matching_projects:
        owner_team_id = str(proj.get("team_id") or "")
        team_res = (
            supabase.table("teams")
            .select("id, leader_id")
            .eq("id", owner_team_id)
            .limit(1)
            .execute()
        )
        if not team_res.data:
            continue
        found_existing_team = True
        team_row = team_res.data[0]
        if not is_participant or str(team_row.get("leader_id")) == str(current_user["id"]):
            authorized_project = proj
            break

    if not found_existing_team:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Owning team record was not found.",
        )

    if not authorized_project:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access another team's project files.",
        )

    return await serve_authorized_project_file(
        file_id,
        matched_project=authorized_project,
        settings=settings,
        range_header=range_header,
        mode=mode,
    )


def _is_missing_draft_table_error(exc: Exception) -> bool:
    err_code = str(getattr(exc, "code", "") or "")
    text = str(exc).lower()
    return (
        err_code in {"42P01", "PGRST205"}
        or "participant_registration_drafts" in text
        and ("does not exist" in text or "could not find" in text)
    )


@router.get("/registration-draft")
async def get_participant_registration_draft(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant")),
) -> dict[str, Any]:
    """Return the authenticated participant's saved pre-registration draft (never auto-submits)."""
    user_id = str(current_user["id"])
    try:
        res = (
            get_supabase_client()
            .table("participant_registration_drafts")
            .select("user_id, payload, updated_at")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Registration drafts are temporarily unavailable. Please try again later.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not load registration draft.",
        ) from exc

    row = (res.data or [None])[0]
    if not row:
        return {"draft": None, "updatedAt": None}
    return {
        "draft": row.get("payload") if isinstance(row.get("payload"), dict) else None,
        "updatedAt": row.get("updated_at"),
    }


@router.put("/registration-draft")
async def save_participant_registration_draft(
    payload: dict[str, Any],
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant")),
) -> dict[str, Any]:
    """
    Save/update the authenticated participant's pre-registration draft.
    Strictly bound to `current_user["id"]` (ignores any client-supplied user_id).
    Never creates teams/projects or submits registration.
    """
    user_id = str(current_user["id"])
    draft_data = payload.get("draft") if isinstance(payload.get("draft"), dict) else payload
    if not isinstance(draft_data, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Draft payload must be a JSON object.",
        )
    allowed_keys = {
        "projectTitle",
        "domain",
        "problemStatement",
        "objectives",
        "technologies",
        "githubUrl",
        "websiteUrl",
        "demoVideoUrl",
        "driveFolderUrl",
        "documentation",
        "teamDetails",
    }
    sanitized = {k: v for k, v in draft_data.items() if k in allowed_keys}
    now = utc_now_iso()
    try:
        sb = get_supabase_client()
        existing = (
            sb.table("participant_registration_drafts")
            .select("user_id")
            .eq("user_id", user_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            sb.table("participant_registration_drafts").update(
                {"payload": sanitized, "updated_at": now}
            ).eq("user_id", user_id).execute()
        else:
            sb.table("participant_registration_drafts").insert(
                {"user_id": user_id, "payload": sanitized, "updated_at": now}
            ).execute()
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Registration drafts are temporarily unavailable. Please try again later.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save registration draft.",
        ) from exc

    return {"draft": sanitized, "updatedAt": now, "saved": True}


@router.post("/registration-draft/documentation")
async def upload_draft_documentation(
    request: Request,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant")),
) -> dict[str, Any]:
    """Upload an application documentation file for a pre-registration draft."""
    form = await request.form()
    upload = form.get("documentation") or form.get("file")
    if not isinstance(upload, UploadFile) or not upload.filename:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Select a valid documentation file to upload.",
        )

    is_supabase_mode = settings.auth_mode.lower() == "supabase"
    file_route_prefix = "/api/participant/files"
    if is_supabase_mode:
        uploaded_meta = await _upload_document_to_supabase_storage(
            upload,
            file_route_prefix=file_route_prefix,
        )
    elif settings.allow_local_uploads:
        uploaded_meta = await _persist_uploaded_file(
            upload,
            settings.upload_path,
            file_route_prefix=file_route_prefix,
            max_bytes=MAX_DOCUMENT_UPLOAD_BYTES,
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document upload storage is currently unavailable.",
        )

    return {"file": uploaded_meta, "uploaded": True}


@router.delete("/registration-draft")
async def delete_participant_registration_draft(
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(require_roles("participant")),
) -> dict[str, Any]:
    """Delete the authenticated participant's saved pre-registration draft."""
    user_id = str(current_user["id"])
    try:
        get_supabase_client().table("participant_registration_drafts").delete().eq(
            "user_id", user_id
        ).execute()
    except Exception as exc:
        if _is_missing_draft_table_error(exc):
            return {"deleted": False}
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not delete registration draft.",
        ) from exc
    return {"deleted": True}
