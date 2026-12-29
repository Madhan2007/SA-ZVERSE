"""
Focused offline tests for strict server-side Google Drive demo video validation
in `GoogleDrivePlaybackService.copy_file_to_organizer_folder()`.

Zero live Google Drive calls, zero Supabase calls, zero secret exposure.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.services.drive_service import (
    MAX_VIDEO_UPLOAD_BYTES,
    GoogleDrivePlaybackService,
)

SOURCE_FILE_ID = "1SourceDemoVideo12345"
ORG_FOLDER_ID = "1OrganizerFolder12345"
COPIED_FILE_ID = "1CopiedDemoVideo99999"


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="test-jwt-secret-key-for-validation-tests!!",
        auth_mode="supabase",
        supabase_url="https://mock.supabase.co",
        supabase_service_role_key="fake-service-role-key",
        GOOGLE_OAUTH_CLIENT_ID="fake-client-id",
        GOOGLE_OAUTH_CLIENT_SECRET="fake-client-secret",
        GOOGLE_OAUTH_REFRESH_TOKEN="fake-refresh-token",
        GOOGLE_DRIVE_ORGANIZER_FOLDER_ID=ORG_FOLDER_ID,
    )


class _FakeAsyncClient:
    """Captures GET (metadata) and POST (files.copy) calls without hitting the network."""

    def __init__(self, meta_payload: dict, copy_payload: dict | None = None) -> None:
        self.meta_payload = meta_payload
        self.copy_payload = copy_payload or {
            "id": COPIED_FILE_ID,
            "name": meta_payload.get("name", "demo.mp4"),
            "mimeType": meta_payload.get("mimeType", "video/mp4"),
            "size": str(meta_payload.get("size", 1024)),
            "parents": [ORG_FOLDER_ID],
            "webViewLink": f"https://drive.google.com/file/d/{COPIED_FILE_ID}/view",
        }
        self.get_calls: list[str] = []
        self.post_calls: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, url: str, **_kwargs):
        self.get_calls.append(url)
        return httpx.Response(200, json=self.meta_payload)

    async def post(self, url: str, **_kwargs):
        if "oauth2.googleapis.com" in url:
            return httpx.Response(200, json={"access_token": "fake-token", "expires_in": 3600})
        self.post_calls.append(url)
        return httpx.Response(200, json=self.copy_payload)


def _run_copy(meta_payload: dict) -> tuple[dict | None, HTTPException | None, _FakeAsyncClient]:
    service = GoogleDrivePlaybackService(settings=_make_settings())
    fake_client = _FakeAsyncClient(meta_payload)

    async def _invoke():
        with (
            patch("app.services.drive_service.httpx.AsyncClient", return_value=fake_client),
        ):
            return await service.copy_file_to_organizer_folder(
                source_file_id=SOURCE_FILE_ID,
                destination_name="team-demo.mp4",
                folder_id=ORG_FOLDER_ID,
            )

    try:
        result = asyncio.run(_invoke())
        return result, None, fake_client
    except HTTPException as exc:
        return None, exc, fake_client


def test_max_video_upload_bytes_constant():
    assert MAX_VIDEO_UPLOAD_BYTES == 100 * 1024 * 1024
    assert MAX_VIDEO_UPLOAD_BYTES == 104857600


@pytest.mark.parametrize(
    ("name", "size_value"),
    [
        ("demo.mp4", str(50 * 1024 * 1024)),
        ("demo.mp4", str(90 * 1024 * 1024)),
        ("demo.mp4", str(99 * 1024 * 1024)),
        ("demo.mp4", str(104857600)),  # Exactly 100 MB -> ACCEPT
        ("DEMO_PROJECT.MP4", str(25 * 1024 * 1024)),  # Uppercase .MP4 -> ACCEPT
    ],
)
def test_valid_mp4_within_limit_succeeds_and_copies(name: str, size_value: str):
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": name,
            "mimeType": "video/mp4",
            "size": size_value,
            "trashed": False,
            "capabilities": {"canCopy": True},
        }
    )

    assert exc is None
    assert result is not None
    assert result["copiedFileId"] == COPIED_FILE_ID
    assert result["mimeType"] == "video/mp4"
    assert len(client.get_calls) == 1
    assert len(client.post_calls) == 1
    assert client.post_calls[0].endswith(f"/files/{SOURCE_FILE_ID}/copy")


@pytest.mark.parametrize(
    "oversize_value",
    [
        str(104857600 + 1),  # Exactly 100 MB + 1 byte -> REJECT 413
        str(150 * 1024 * 1024),  # 150 MB -> REJECT 413
    ],
)
def test_mp4_exceeding_100mb_rejected_with_413_before_copy(oversize_value: str):
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": "large-demo.mp4",
            "mimeType": "video/mp4",
            "size": oversize_value,
            "trashed": False,
            "capabilities": {"canCopy": True},
        }
    )

    assert result is None
    assert exc is not None
    assert exc.status_code == 413
    assert exc.detail == "Demo video must not exceed 100 MB."
    assert client.post_calls == []


@pytest.mark.parametrize(
    ("name", "mime_type"),
    [
        ("demo.mov", "video/quicktime"),
        ("demo.avi", "video/x-msvideo"),
        ("demo.webm", "video/webm"),
        ("demo.mkv", "video/x-matroska"),
        ("fake.mp4", "application/pdf"),
        ("fake.mp4", "text/plain"),
        ("demo.mp4", ""),
        ("demo.mp4", None),
    ],
)
def test_invalid_mime_type_rejected_before_copy(name: str, mime_type: str | None):
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": name,
            "mimeType": mime_type,
            "size": "102400",
            "trashed": False,
            "capabilities": {"canCopy": True},
        }
    )

    assert result is None
    assert exc is not None
    assert exc.status_code == 422
    assert exc.detail == "Only MP4 video files are accepted."
    assert client.post_calls == []


@pytest.mark.parametrize("name", ["demo.mov", "demo.avi", "demo.webm", "demo.mkv", "noext", ""])
def test_video_mp4_mime_with_non_mp4_extension_rejected_before_copy(name: str):
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": name,
            "mimeType": "video/mp4",
            "size": "102400",
            "trashed": False,
            "capabilities": {"canCopy": True},
        }
    )

    assert result is None
    assert exc is not None
    assert exc.status_code == 422
    assert exc.detail == "Demo video must be an MP4 file."
    assert client.post_calls == []


@pytest.mark.parametrize(
    "bad_size",
    [None, "", "   ", "unknown", "-100", "0", "12.5", True, False],
)
def test_missing_or_invalid_file_size_rejected_before_copy(bad_size):
    meta = {
        "id": SOURCE_FILE_ID,
        "name": "demo.mp4",
        "mimeType": "video/mp4",
        "trashed": False,
        "capabilities": {"canCopy": True},
    }
    if bad_size is not None:
        meta["size"] = bad_size

    result, exc, client = _run_copy(meta)

    assert result is None
    assert exc is not None
    assert exc.status_code == 422
    assert exc.detail == "Unable to verify demo video size. Please check your Google Drive file."
    assert client.post_calls == []


def test_trashed_file_rejected_before_copy():
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": "demo.mp4",
            "mimeType": "video/mp4",
            "size": "102400",
            "trashed": True,
            "capabilities": {"canCopy": True},
        }
    )

    assert result is None
    assert exc is not None
    assert exc.status_code == 422
    assert "trash" in exc.detail.lower()
    assert client.post_calls == []


def test_folder_rejected_before_copy():
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": "Project Folder",
            "mimeType": "application/vnd.google-apps.folder",
            "trashed": False,
        }
    )

    assert result is None
    assert exc is not None
    assert exc.status_code == 422
    assert "folder" in exc.detail.lower()
    assert client.post_calls == []


def test_can_copy_false_rejected_before_copy():
    result, exc, client = _run_copy(
        {
            "id": SOURCE_FILE_ID,
            "name": "demo.mp4",
            "mimeType": "video/mp4",
            "size": "102400",
            "trashed": False,
            "capabilities": {"canCopy": False},
        }
    )

    assert result is None
    assert exc is not None
    assert exc.status_code == 422
    assert "copying is disabled" in exc.detail.lower()
    assert client.post_calls == []


def test_source_video_endpoint_never_uses_organizer_token_in_direct_mode():
    from app.services.drive_service import serve_authorized_project_file
    import json

    settings = _make_settings()
    assert settings.google_oauth_refresh_token
    service = GoogleDrivePlaybackService(settings=settings)
    with patch.object(service, "_get_oauth_access_token", side_effect=AssertionError):
        result = asyncio.run(serve_authorized_project_file(
            SOURCE_FILE_ID,
            {"demo_video_url": f"https://drive.google.com/file/d/{SOURCE_FILE_ID}/view"},
            settings, mode="stream", playback_service=service,
        ))
    assert json.loads(result.body)["mode"] == "preview"
