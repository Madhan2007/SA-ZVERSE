"""Verify the original project files before accepting a submission."""
import os
import re
from typing import Any

from fastapi import HTTPException

from app.core.config import Settings
from app.services.drive_service import verify_public_video

MAX_DOCUMENT_UPLOAD_BYTES = 15 * 1024 * 1024


def uses_hosted_storage(settings: Settings) -> bool:
    return os.getenv("VERCEL") == "1" or not settings.allow_local_uploads or settings.environment.lower() not in {
        "dev", "development", "test", "testing", "local"
    }


def check_report(client: Any, url: str) -> None:
    match = re.fullmatch(r"/api/participant/files/(sb-[0-9a-f]{32}_[\w.-]+[.]docx)", url, re.I)
    if not match:
        raise HTTPException(422, "Upload your project documentation as a DOCX file.")
    try:
        info = client.storage.from_("project-documents").info(match.group(1))
        size = int(info["metadata"]["size"])
    except Exception as exc:
        raise HTTPException(422, "Cannot verify the DOCX file. Please upload it again.") from exc
    if not 0 < size <= MAX_DOCUMENT_UPLOAD_BYTES:
        raise HTTPException(422, "Upload a non-empty DOCX file of 15 MB or smaller.")


async def check_project_files(client: Any, file_id: str | None, reports: list[dict],
                              *, uploading_doc: bool = False) -> None:
    if not file_id:
        raise HTTPException(422, "A Google Drive MP4 video under 100 MB is required.")
    if not uploading_doc:
        if len(reports) != 1:
            raise HTTPException(422, "Upload one DOCX file with your demo video.")
        check_report(client, str(reports[0].get("url") or ""))
    await verify_public_video(file_id)
