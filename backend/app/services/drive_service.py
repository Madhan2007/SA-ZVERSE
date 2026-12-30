from __future__ import annotations

from email.message import Message
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

import httpx
import jwt
from fastapi import HTTPException, status
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from app.core.config import Settings, get_settings

STORED_DOCUMENT_ID = re.compile(r"sb-[0-9a-f]{32}_[\w.-]{1,255}")


def valid_project_file_id(file_id: str) -> bool:
    return bool(STORED_DOCUMENT_ID.fullmatch(file_id) or re.fullmatch(r"[a-zA-Z0-9_-]{8,128}", file_id))


DRIVE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{10,}$")
DRIVE_FILE_PATH_PATTERN = re.compile(r"^/file/d/([a-zA-Z0-9_-]{10,})(?:/.*)?$")
DRIVE_FOLDER_PATH_PATTERN = re.compile(
    r"^/drive/(?:u/\d+/)?folders/([a-zA-Z0-9_-]{10,})(?:/.*)?$"
)
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
GOOGLE_DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
GOOGLE_FOLDER_MIME = "application/vnd.google-apps.folder"
MAX_VIDEO_UPLOAD_BYTES = 100_000_000  # exclusive, decimal MB
ALLOWED_DEMO_VIDEO_MIME = "video/mp4"

VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
PPT_EXTENSIONS = {".ppt", ".pptx", ".odp", ".key"}
PPT_MIMES = {
    "application/vnd.google-apps.presentation",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
DOC_EXTENSIONS = {".pdf", ".doc", ".docx", ".md", ".txt", ".rtf"}
DOC_MIMES = {
    "application/pdf",
    "application/vnd.google-apps.document",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
    "text/markdown",
}


def extract_google_drive_folder_id(url: str) -> str:
    """
    Validate a Google Drive folder URL and extract its FOLDER_ID.

    Supported formats:
    - https://drive.google.com/drive/folders/<FOLDER_ID>
    - https://drive.google.com/drive/folders/<FOLDER_ID>?usp=sharing
    - https://drive.google.com/drive/u/0/folders/<FOLDER_ID>
    - https://drive.google.com/folderview?id=<FOLDER_ID>
    """
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Google Drive folder URL cannot be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or parsed.netloc.lower() not in {
        "drive.google.com",
        "www.drive.google.com",
    }:
        raise ValueError(
            "Invalid Google Drive folder URL. Use https://drive.google.com/drive/folders/<FOLDER_ID>."
        )

    folder_id: str | None = None
    path_match = DRIVE_FOLDER_PATH_PATTERN.match(parsed.path or "")
    if path_match:
        folder_id = path_match.group(1)
    elif parsed.path in {"/folderview", "/folderview/"}:
        query_ids = parse_qs(parsed.query).get("id", [])
        if query_ids:
            folder_id = query_ids[0].strip()

    if not folder_id or not DRIVE_ID_PATTERN.match(folder_id):
        raise ValueError(
            "Could not extract a valid Google Drive folder ID. "
            "Use https://drive.google.com/drive/folders/<FOLDER_ID>."
        )

    return folder_id


def build_drive_folder_url(folder_id: str) -> str:
    """Return the canonical Google Drive folder URL."""
    return f"https://drive.google.com/drive/folders/{folder_id}"


def classify_folder_files(files: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Inspect files inside a submitted Google Drive folder and map them to the
    required categories: Demo Video, Documentation, PPT/Presentation,
    Architecture Diagram, and optional Supporting Files.
    """
    demo_videos: list[dict[str, Any]] = []
    presentations: list[dict[str, Any]] = []
    architecture_diagrams: list[dict[str, Any]] = []
    documentation: list[dict[str, Any]] = []
    supporting_files: list[dict[str, Any]] = []

    for raw in files:
        fid = str(raw.get("id") or "").strip()
        name = str(raw.get("name") or "").strip()
        mime = str(raw.get("mimeType") or "").lower()
        if not fid or not name or mime == GOOGLE_FOLDER_MIME:
            continue

        lower_name = name.lower()
        ext = Path(lower_name).suffix
        entry = {
            "fileId": fid,
            "name": name,
            "fileName": name,
            "mimeType": raw.get("mimeType") or "",
            "sizeBytes": int(raw["size"]) if str(raw.get("size", "")).isdigit() else None,
            "url": f"/api/evaluator/files/{fid}",
            "previewUrl": build_drive_preview_url(fid),
            "source": "drive_folder",
        }

        if mime.startswith("video/") or ext in VIDEO_EXTENSIONS:
            entry["category"] = "demo_video"
            demo_videos.append(entry)
        elif (
            mime in PPT_MIMES
            or ext in PPT_EXTENSIONS
            or (
                (mime == "application/pdf" or ext == ".pdf")
                and any(tok in lower_name for tok in ("ppt", "presentation", "slides", "deck"))
            )
        ):
            entry["category"] = "presentation"
            presentations.append(entry)
        elif (
            mime.startswith("image/")
            or ext in IMAGE_EXTENSIONS
            or (
                (mime == "application/pdf" or ext == ".pdf")
                and any(tok in lower_name for tok in ("architecture", "arch", "diagram"))
            )
        ):
            entry["category"] = "architecture_diagram"
            architecture_diagrams.append(entry)
        elif mime in DOC_MIMES or ext in DOC_EXTENSIONS:
            entry["category"] = "documentation"
            documentation.append(entry)
        else:
            entry["category"] = "supporting"
            supporting_files.append(entry)

    missing_required: list[str] = []
    if not demo_videos:
        missing_required.append("Project Demo Video")
    if not documentation:
        missing_required.append("Project Documentation")
    if not presentations:
        missing_required.append("PPT / Presentation")
    if not architecture_diagrams:
        missing_required.append("Architecture Diagram")

    return {
        "demo_videos": demo_videos,
        "documentation": documentation,
        "presentations": presentations,
        "architecture_diagrams": architecture_diagrams,
        "supporting_files": supporting_files,
        "all_files": (
            demo_videos
            + documentation
            + presentations
            + architecture_diagrams
            + supporting_files
        ),
        "checklist": {
            "demoVideo": len(demo_videos) > 0,
            "documentation": len(documentation) > 0,
            "presentation": len(presentations) > 0,
            "architectureDiagram": len(architecture_diagrams) > 0,
            "supportingFilesCount": len(supporting_files),
        },
        "missing_required": missing_required,
    }


def extract_google_drive_file_id(url: str) -> str:
    """
    Validate a Google Drive video URL and extract its FILE_ID.

    Supported formats:
    - https://drive.google.com/file/d/<FILE_ID>/view?...
    - https://drive.google.com/file/d/<FILE_ID>/preview
    - https://drive.google.com/open?id=<FILE_ID>
    - https://drive.google.com/uc?id=<FILE_ID>
    """
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("Google Drive URL cannot be empty.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValueError("Google Drive URL contains invalid control characters.")

    parsed = urlparse(cleaned)
    if (
        parsed.scheme.lower() != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.netloc.lower() not in {
            "drive.google.com",
            "www.drive.google.com",
        }
    ):
        raise ValueError(
            "Invalid Google Drive URL. Use https://drive.google.com/file/d/<FILE_ID>/view "
            "or https://drive.google.com/open?id=<FILE_ID>."
        )

    file_id: str | None = None
    path_match = DRIVE_FILE_PATH_PATTERN.match(parsed.path or "")
    if path_match:
        file_id = path_match.group(1)
    elif parsed.path in {"/open", "/open/", "/uc", "/uc/"}:
        query_ids = parse_qs(parsed.query).get("id", [])
        if query_ids:
            file_id = query_ids[0].strip()

    if not file_id or not DRIVE_ID_PATTERN.match(file_id):
        raise ValueError(
            "Could not extract a valid Google Drive FILE_ID from the URL. "
            "Supported formats: https://drive.google.com/file/d/<FILE_ID>/... "
            "or https://drive.google.com/open?id=<FILE_ID>."
        )

    return file_id


def build_drive_preview_url(file_id: str) -> str:
    """Return the validated embeddable Google Drive preview URL."""
    return f"https://drive.google.com/file/d/{file_id}/preview"


def build_drive_view_url(file_id: str) -> str:
    """Return the canonical Google Drive file view URL."""
    return f"https://drive.google.com/file/d/{file_id}/view"


def _sanitize_drive_filename(name: str, fallback: str = "demo-video.mp4") -> str:
    cleaned = "".join(
        ch if ord(ch) >= 32 and ord(ch) != 127 and ch not in {"/", "\\"} else "_"
        for ch in (name or "").strip()
    )
    cleaned = " ".join(cleaned.split())
    return (cleaned[:180] or fallback)


def _extract_drive_error_reason(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except Exception:
        return ""
    err = payload.get("error")
    if isinstance(err, dict):
        errors = err.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            return str(errors[0].get("reason") or "")
        return str(err.get("status") or "")
    return ""


def _validate_demo_video_metadata(meta: dict[str, Any]) -> tuple[str, str, int]:
    """
    Strictly validate Google Drive metadata for a participant demo video
    before calling files.copy:
    - Not trashed
    - Not a folder
    - MIME type is strictly video/mp4
    - Filename ends with .mp4 (case-insensitive)
    - Actual size is present, valid, positive, and < 100000000 bytes (100 MB)
    """
    if meta.get("trashed"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The submitted Google Drive video file is in the trash.",
        )

    mime = str(meta.get("mimeType") or "").strip().lower()
    if mime == GOOGLE_FOLDER_MIME:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The submitted Google Drive link points to a folder, not a video file.",
        )
    if mime != ALLOWED_DEMO_VIDEO_MIME:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Only MP4 video files are accepted.",
        )

    raw_name = meta.get("name")
    orig_name = str(raw_name).strip() if raw_name is not None else ""
    ext = Path(orig_name.lower()).suffix
    if not orig_name or ext != ".mp4":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Demo video must be an MP4 file.",
        )

    raw_size = meta.get("size")
    if raw_size is None or isinstance(raw_size, bool):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unable to verify demo video size. Please check your Google Drive file.",
        )
    size_str = str(raw_size).strip()
    if not size_str.isdigit():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unable to verify demo video size. Please check your Google Drive file.",
        )
    file_size_bytes = int(size_str)
    if file_size_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Unable to verify demo video size. Please check your Google Drive file.",
        )
    if file_size_bytes >= MAX_VIDEO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Demo video must be less than 100 MB. Compress it and try again.",
        )

    return orig_name, mime, file_size_bytes


async def verify_public_video(file_id: str) -> int:
    """Read only the first bytes of the public original, never the transcoded preview."""
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            async with client.stream(
                "GET", "https://drive.usercontent.google.com/download",
                params={"id": file_id, "export": "download", "confirm": "t"},
                headers={"Range": "bytes=0-11", "Accept-Encoding": "identity"},
            ) as response:
                if response.status_code == 429 or response.status_code >= 500:
                    raise HTTPException(503, "Google Drive is busy. Retry video verification shortly.")
                mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if response.status_code not in (200, 206) or mime.startswith("text/"):
                    raise HTTPException(422, "Cannot verify your video. Set Drive sharing to Anyone with the link (Viewer), allow downloads and retry.")
                if response.status_code == 206:
                    match = re.fullmatch(r"bytes 0-11/([0-9]+)", response.headers.get("content-range", ""))
                    size = match.group(1) if match else None
                else:
                    size = response.headers.get("content-length")
                disposition = Message()
                disposition["Content-Disposition"] = response.headers.get("content-disposition", "")
                _, _, total = _validate_demo_video_metadata({
                    "name": disposition.get_filename(), "mimeType": mime, "size": size,
                })
                header = await anext(response.aiter_bytes(chunk_size=12), b"")
                if total < 12 or header[4:8] != b"ftyp":
                    raise HTTPException(422, "Upload a valid MP4 demo video to Google Drive.")
                return total
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Could not reach Google Drive to check video size. Please retry.") from exc


class GoogleDrivePlaybackService:
    """Handles authenticated video streaming via Google Service Account or preview fallback."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._cached_token: str | None = None
        self._token_expires_at: float = 0.0
        self._cached_oauth_token: str | None = None
        self._oauth_token_expires_at: float = 0.0

    def _load_service_account_info(self) -> dict[str, Any] | None:
        raw_json = self.settings.google_service_account_json.strip()
        if raw_json:
            try:
                return json.loads(raw_json)
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Google Drive access is not configured properly. Please contact the event administrator.",
                ) from exc

        file_path = self.settings.google_service_account_file.strip()
        if file_path:
            path = Path(file_path)
            if not path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Google Drive credentials could not be loaded. Please contact the event administrator.",
                )
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Google Drive credentials could not be read. Please contact the event administrator.",
                ) from exc

        return None

    def has_service_account(self) -> bool:
        return bool(
            self.settings.google_service_account_json.strip()
            or self.settings.google_service_account_file.strip()
        )

    def has_oauth_credentials(self) -> bool:
        return bool(
            self.settings.google_oauth_client_id.strip()
            and self.settings.google_oauth_client_secret.strip()
            and self.settings.google_oauth_refresh_token.strip()
        )

    def get_organizer_folder_id(self) -> str:
        folder_id = self.settings.google_drive_organizer_folder_id.strip()
        return folder_id if folder_id and DRIVE_ID_PATTERN.match(folder_id) else ""

    def is_organizer_copy_configured(self) -> bool:
        return self.settings.drive_copy_enabled and self.has_oauth_credentials() and bool(self.get_organizer_folder_id())

    def get_share_target_email(self) -> str:
        """Return only the non-secret organizer or service-account email if configured."""
        organizer_email = self.settings.google_drive_organizer_email.strip()
        if organizer_email:
            return organizer_email
        if not self.has_service_account():
            return ""
        try:
            info = self._load_service_account_info() or {}
            return str(info.get("client_email") or "").strip()
        except HTTPException:
            return ""

    async def _get_oauth_access_token(self) -> str:
        now = time.time()
        if self._cached_oauth_token and now < (self._oauth_token_expires_at - 60):
            return self._cached_oauth_token

        if not self.has_oauth_credentials():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google Drive video storage is temporarily unavailable. Please contact the event administrator.",
            )

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    GOOGLE_TOKEN_URI,
                    data={
                        "client_id": self.settings.google_oauth_client_id.strip(),
                        "client_secret": self.settings.google_oauth_client_secret.strip(),
                        "refresh_token": self.settings.google_oauth_refresh_token.strip(),
                        "grant_type": "refresh_token",
                    },
                )
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Timed out connecting to Google Drive. Please try again.",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not reach Google Drive right now. Please try again.",
            ) from exc

        if response.status_code != 200:
            error_code = ""
            try:
                error_code = str(response.json().get("error") or "")
            except Exception:
                error_code = ""
            if error_code == "invalid_grant":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        "Organizer Google Drive access needs to be reconnected by the "
                        "event administrator."
                    ),
                )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not connect to Google Drive right now. Please try again later.",
            )

        token_data = response.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not connect to Google Drive right now. Please try again later.",
            )

        expires_in = int(token_data.get("expires_in", 3600))
        self._cached_oauth_token = access_token
        self._oauth_token_expires_at = now + expires_in
        return access_token

    async def copy_file_to_organizer_folder(
        self,
        source_file_id: str,
        *,
        destination_name: str | None = None,
        folder_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Verify a participant-submitted Google Drive video file and perform a
        server-side files.copy into the organizer's personal Google Drive folder
        using the organizer account's free OAuth 2.0 refresh token.
        """
        if not DRIVE_ID_PATTERN.match(source_file_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid Google Drive file ID format.",
            )

        target_folder_id = (folder_id or self.get_organizer_folder_id()).strip()
        if not target_folder_id or not DRIVE_ID_PATTERN.match(target_folder_id):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Organizer Google Drive destination folder ID is not configured.",
            )

        access_token = await self._get_oauth_access_token()
        headers = {"Authorization": f"Bearer {access_token}"}

        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                meta_resp = await client.get(
                    f"https://www.googleapis.com/drive/v3/files/{source_file_id}",
                    params={
                        "fields": "id,name,mimeType,size,trashed,capabilities(canCopy)",
                        "supportsAllDrives": "true",
                    },
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail="Timed out checking the Google Drive video metadata. Please retry.",
                ) from exc
            except httpx.RequestError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Could not reach Google Drive while checking the video file.",
                ) from exc

            if meta_resp.status_code in {401, 403, 404}:
                share_hint = self.settings.google_drive_organizer_email.strip()
                target_desc = (
                    f" ({share_hint})" if share_hint else " (organizer Google account)"
                )
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Google Drive video is not accessible to the organizer account{target_desc}. "
                        "Share the file with Viewer permission (or enable link sharing) and retry."
                    ),
                )
            if meta_resp.status_code == 429:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Google Drive API rate limit reached. Please retry in a few moments.",
                )
            if meta_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Google Drive API returned HTTP {meta_resp.status_code} while checking video.",
                )

            meta = meta_resp.json()
            orig_name, mime, _file_size_bytes = _validate_demo_video_metadata(meta)

            capabilities = meta.get("capabilities") or {}
            if capabilities.get("canCopy") is False:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        "Copying is disabled on this Google Drive video. In Share settings, "
                        "allow viewers to download/print/copy (or grant Editor access) and retry."
                    ),
                )

            copy_name = _sanitize_drive_filename(destination_name or orig_name)
            try:
                copy_resp = await client.post(
                    f"https://www.googleapis.com/drive/v3/files/{source_file_id}/copy",
                    params={
                        "supportsAllDrives": "true",
                        "fields": "id,name,mimeType,size,parents,webViewLink",
                    },
                    json={
                        "name": copy_name,
                        "parents": [target_folder_id],
                    },
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail="Timed out copying the Google Drive video. Please retry.",
                ) from exc
            except httpx.RequestError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Could not reach Google Drive while copying the video.",
                ) from exc

            if copy_resp.status_code == 403:
                reason = _extract_drive_error_reason(copy_resp)
                if reason in {"storageQuotaExceeded", "quotaExceeded", "userRateLimitExceeded"}:
                    raise HTTPException(
                        status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
                        detail=(
                            "Organizer Google Drive storage quota or daily 750 GB copy limit "
                            "has been reached. Contact the event organizer."
                        ),
                    )
                if reason == "cannotCopyFile":
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=(
                            "Google Drive blocked copying this file. Enable download/copy for "
                            "viewers in sharing settings and retry."
                        ),
                    )
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        "Organizer account does not have permission to copy this video into "
                        "the destination folder."
                    ),
                )
            if copy_resp.status_code == 404:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        "Source video or organizer destination folder was not found in Google Drive."
                    ),
                )
            if copy_resp.status_code == 429:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Google Drive API rate limit reached while copying video. Please retry.",
                )
            if copy_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Google Drive API returned HTTP {copy_resp.status_code} while copying video.",
                )

            copied = copy_resp.json()

        copied_file_id = str(copied.get("id") or "").strip()
        if not copied_file_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Google Drive copy response did not include a file ID.",
            )

        size_raw = copied.get("size")
        return {
            "copiedFileId": copied_file_id,
            "copiedFileName": str(copied.get("name") or copy_name),
            "copiedFileUrl": str(
                copied.get("webViewLink") or build_drive_view_url(copied_file_id)
            ),
            "copiedPreviewUrl": build_drive_preview_url(copied_file_id),
            "sourceFileId": source_file_id,
            "organizerFolderId": target_folder_id,
            "mimeType": str(copied.get("mimeType") or meta.get("mimeType") or "video/mp4"),
            "sizeBytes": int(size_raw) if str(size_raw or "").isdigit() else None,
            "copiedAt": datetime.now(timezone.utc).isoformat(),
        }

    async def trash_copied_file(self, file_id: str) -> bool:
        """Best-effort trash cleanup for a previously copied organizer Drive file."""
        if (
            not file_id
            or file_id.startswith("local-")
            or not DRIVE_ID_PATTERN.match(file_id)
            or not self.has_oauth_credentials()
        ):
            return False
        try:
            access_token = await self._get_oauth_access_token()
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.patch(
                    f"https://www.googleapis.com/drive/v3/files/{file_id}",
                    params={"supportsAllDrives": "true"},
                    json={"trashed": True},
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            return resp.status_code == 200
        except Exception:
            return False

    async def verify_and_list_folder(self, folder_id: str) -> dict[str, Any]:
        """
        Verify that the configured Google Drive Service Account can access the
        submitted folder, confirm it is a non-trashed folder, and classify its contents.
        """
        if not DRIVE_ID_PATTERN.match(folder_id):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid Google Drive folder ID format.",
            )

        using_service_account = self.has_service_account()
        if not using_service_account and not self.has_oauth_credentials():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Google Drive verification is not configured on the server; "
                    "folder accessibility cannot be verified."
                ),
            )

        access_token = (
            await self._get_access_token()
            if using_service_account
            else await self._get_oauth_access_token()
        )
        headers = {"Authorization": f"Bearer {access_token}"}

        async with httpx.AsyncClient(timeout=20.0) as client:
            meta_resp = await client.get(
                f"https://www.googleapis.com/drive/v3/files/{folder_id}",
                params={"fields": "id,name,mimeType,trashed", "supportsAllDrives": "true"},
                headers=headers,
            )

            if meta_resp.status_code in {401, 403, 404}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        "Google Drive folder is not accessible to the evaluation service. "
                        "Share the folder with Restricted access (Viewer permission) to the "
                        "authorized evaluation Google account and try again."
                    ),
                )
            if meta_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Google Drive API returned HTTP {meta_resp.status_code} while verifying folder.",
                )

            meta = meta_resp.json()
            if meta.get("trashed"):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="The submitted Google Drive folder is in the trash.",
                )
            if meta.get("mimeType") != GOOGLE_FOLDER_MIME:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="The submitted Google Drive URL does not point to a folder.",
                )

            list_resp = await client.get(
                "https://www.googleapis.com/drive/v3/files",
                params={
                    "q": f"'{folder_id}' in parents and trashed = false",
                    "fields": "files(id,name,mimeType,size)",
                    "pageSize": 100,
                    "supportsAllDrives": "true",
                    "includeItemsFromAllDrives": "true",
                },
                headers=headers,
            )
            if list_resp.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Google Drive API returned HTTP {list_resp.status_code} while listing folder contents.",
                )

            files = list_resp.json().get("files") or []

        classified = classify_folder_files(files)
        return {
            "folder_id": folder_id,
            "folder_name": str(meta.get("name") or ""),
            "folder_url": build_drive_folder_url(folder_id),
            **classified,
        }

    async def _get_access_token(self) -> str:
        now = time.time()
        if self._cached_token and now < (self._token_expires_at - 60):
            return self._cached_token

        info = self._load_service_account_info()
        if not info:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Google Drive playback is temporarily unavailable. Please contact the event administrator.",
            )

        client_email = info.get("client_email")
        private_key = info.get("private_key")
        token_uri = info.get("token_uri") or GOOGLE_TOKEN_URI
        if not client_email or not private_key:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Google Drive credentials are incomplete. Please contact the event administrator.",
            )

        assertion_payload = {
            "iss": client_email,
            "scope": GOOGLE_DRIVE_READONLY_SCOPE,
            "aud": token_uri,
            "iat": int(now),
            "exp": int(now + 3600),
        }
        assertion = jwt.encode(assertion_payload, private_key, algorithm="RS256")

        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                token_uri,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not connect to Google Drive for file playback. Please try again later.",
            )

        token_data = response.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not connect to Google Drive for file playback. Please try again later.",
            )

        expires_in = int(token_data.get("expires_in", 3600))
        self._cached_token = access_token
        self._token_expires_at = now + expires_in
        return access_token

    async def stream_or_preview(
        self,
        file_id: str,
        *,
        demo_video_url: str | None = None,
        range_header: str | None = None,
        mode: str | None = None,
    ) -> StreamingResponse | JSONResponse:
        """
        Stream media bytes from Google Drive API (files.get?alt=media) when a
        Service Account is configured, or return a validated embeddable preview URL.
        """
        if not DRIVE_ID_PATTERN.match(file_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Google Drive file_id format.",
            )

        preview_url = build_drive_preview_url(file_id)

        if mode == "preview" or (
            not self.has_service_account() and not self.has_oauth_credentials()
        ):
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={
                    "file_id": file_id,
                    "mode": "preview",
                    "preview_url": preview_url,
                    "embed_url": preview_url,
                    "demo_video_url": demo_video_url,
                },
            )

        using_service_account = self.has_service_account()
        account_label = (
            "Service Account" if using_service_account else "configured Google account"
        )
        access_token = (
            await self._get_access_token()
            if using_service_account
            else await self._get_oauth_access_token()
        )
        drive_url = f"https://www.googleapis.com/drive/v3/files/{file_id}"
        headers = {"Authorization": f"Bearer {access_token}"}
        if range_header:
            headers["Range"] = range_header

        client = httpx.AsyncClient(timeout=httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0))
        req = client.build_request(
            "GET",
            drive_url,
            params={"alt": "media", "supportsAllDrives": "true"},
            headers=headers,
        )
        try:
            drive_resp = await client.send(req, stream=True)
        except httpx.TimeoutException as exc:
            await client.aclose()
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Timed out connecting to Google Drive for file playback.",
            ) from exc
        except httpx.RequestError as exc:
            await client.aclose()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not reach Google Drive for file playback.",
            ) from exc

        if drive_resp.status_code in {400, 401, 403, 404}:
            await drive_resp.aclose()
            await client.aclose()
            # If the Drive file is link-shared rather than accessible to the configured account,
            # fall back to returning the validated embeddable preview URL unless stream was forced.
            if mode != "stream":
                return JSONResponse(
                    status_code=status.HTTP_200_OK,
                    content={
                        "file_id": file_id,
                        "mode": "preview",
                        "preview_url": preview_url,
                        "embed_url": preview_url,
                        "demo_video_url": demo_video_url,
                        "note": (
                            f"{account_label} could not read file directly; "
                            "returning embeddable preview URL."
                        ),
                    },
                )
            raise HTTPException(
                status_code=drive_resp.status_code,
                detail=f"Google Drive file is not accessible to the {account_label}.",
            )

        if drive_resp.status_code not in {200, 206}:
            await drive_resp.aclose()
            await client.aclose()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Google Drive API returned HTTP {drive_resp.status_code}.",
            )

        response_headers = {
            "Accept-Ranges": drive_resp.headers.get("Accept-Ranges", "bytes"),
            "Cache-Control": "private, no-store",
        }
        for header_name in ("Content-Length", "Content-Range", "Content-Disposition"):
            if header_name in drive_resp.headers:
                response_headers[header_name] = drive_resp.headers[header_name]

        content_type = drive_resp.headers.get("Content-Type", "video/mp4")

        async def _iter_chunks():
            try:
                async for chunk in drive_resp.aiter_bytes(chunk_size=262_144):
                    yield chunk
            finally:
                await drive_resp.aclose()
                await client.aclose()

        return StreamingResponse(
            _iter_chunks(),
            status_code=drive_resp.status_code,
            media_type=content_type,
            headers=response_headers,
        )


drive_playback_service = GoogleDrivePlaybackService()


async def serve_authorized_project_file(
    file_id: str,
    matched_project: dict[str, Any],
    settings: Settings,
    range_header: str | None = None,
    mode: str | None = None,
    playback_service: GoogleDrivePlaybackService | None = None,
) -> Any:
    """Serve an authorized local upload, Supabase Storage object, or Google Drive file for a verified project."""
    if file_id.startswith("sb-"):
        if not STORED_DOCUMENT_ID.fullmatch(file_id):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid file identifier.")
        from app.services.supabase_client import get_supabase_client

        sb = get_supabase_client()
        try:
            data = sb.storage.from_("project-documents").download(file_id)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Uploaded document not found.",
            ) from exc
        raw_name = file_id.split("_", 1)[-1] if "_" in file_id else file_id
        return Response(
            content=data,
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(raw_name)}",
                "X-Content-Type-Options": "nosniff",
            },
        )

    if file_id.startswith("local-"):
        upload_dir = settings.upload_path.resolve()
        matches = [
            p
            for p in upload_dir.glob(f"{file_id}_*")
            if p.is_file() and p.resolve().parent == upload_dir
        ]
        if not matches:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Uploaded file not found.",
            )
        file_path = matches[0]
        return FileResponse(
            path=file_path,
            filename=file_path.name.split("_", 1)[-1],
        )

    demo_video_url = matched_project.get("demo_video_url")
    service = playback_service or drive_playback_service
    # A submitted Drive URL grants no permission to use the organizer's account.
    # Keep archived files (different IDs) and non-video attachments on their existing path.
    if demo_video_url and not settings.drive_copy_enabled:
        try:
            source_id = extract_google_drive_file_id(demo_video_url)
        except ValueError:
            source_id = None
        if file_id == source_id:
            mode = "preview"
    return await service.stream_or_preview(
        file_id,
        demo_video_url=demo_video_url,
        range_header=range_header,
        mode=mode,
    )
