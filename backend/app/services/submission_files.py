"""Verify the original project files before accepting a submission."""
import os
from typing import Any

from fastapi import HTTPException

from app.core.config import Settings
from app.services.drive_service import STORED_DOCUMENT_ID, verify_public_video

MAX_DOCUMENT_UPLOAD_BYTES = 15 * 1024 * 1024


def uses_hosted_storage(settings: Settings) -> bool:
    return os.getenv("VERCEL") == "1" or not settings.allow_local_uploads or settings.environment.lower() not in {
        "dev", "development", "test", "testing", "local"
    }


def check_report(client: Any, url: str) -> None:
    prefix = "/api/participant/files/"
    key = url.removeprefix(prefix)
    if not url.startswith(prefix) or not STORED_DOCUMENT_ID.fullmatch(key):
        raise HTTPException(422, "Upload your project documentation using the file picker.")
    bucket = client.storage.from_("project-documents")
    try:
        info = bucket.info(key)
        size = int(info["size"] if "size" in info else info["metadata"]["size"])
    except Exception:
        # Older storage clients and deployments may not expose object metadata.
        try:
            data = bucket.download(key)
            if not isinstance(data, bytes):
                raise ValueError("No file returned")
            size = len(data)
        except Exception as exc:
            raise HTTPException(422, "Could not read your saved documentation. Retry or select the file again.") from exc
    if not 0 < size <= MAX_DOCUMENT_UPLOAD_BYTES:
        raise HTTPException(422, "Upload a non-empty documentation file of 15 MB or smaller.")


async def check_project_files(client: Any, file_id: str | None, reports: list[dict],
                              *, uploading_doc: bool = False) -> None:
    if not file_id:
        raise HTTPException(422, "A Google Drive MP4 video under 100 MB is required.")
    if not uploading_doc:
        if len(reports) != 1:
            raise HTTPException(422, "Upload one documentation file with your demo video.")
        check_report(client, str(reports[0].get("url") or ""))
    await verify_public_video(file_id)
