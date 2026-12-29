"""
Offline tests for `verify_and_list_folder()` OAuth fallback and
`POST /api/participant/registration` with and without optional `drive_folder_url`.

Zero live Supabase writes, zero live Google Drive calls, zero secret exposure.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.services.drive_service import GoogleDrivePlaybackService

FAKE_SUPABASE_URL = "https://mock-folder.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SB_JWT_SECRET = "supabase-folder-test-hs256-secret-32chars!!"
LEADER_ID = "11111111-1111-1111-1111-111111111111"
DOMAIN_ID = "dddd0000-0000-0000-0000-000000000001"
HACK_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
VALID_FOLDER_ID = "1ValidTestFolderId12345"
VALID_FOLDER_URL = f"https://drive.google.com/drive/folders/{VALID_FOLDER_ID}"


class _MockResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _MockAsyncClient:
    def __init__(self, responses: list[_MockResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, dict | None, dict | None]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, url: str, params=None, headers=None):
        self.calls.append((url, params, headers))
        return self._responses.pop(0)


def _folder_responses() -> list[_MockResponse]:
    return [
        _MockResponse(
            200,
            {
                "id": VALID_FOLDER_ID,
                "name": "TeamAlpha_Leader_CSE",
                "mimeType": "application/vnd.google-apps.folder",
                "trashed": False,
            },
        ),
        _MockResponse(
            200,
            {
                "files": [
                    {"id": "1DemoVidFile12345", "name": "demo.mp4", "mimeType": "video/mp4", "size": "100"},
                    {"id": "1DocFile12345678", "name": "report.pdf", "mimeType": "application/pdf", "size": "50"},
                    {"id": "1DeckFile1234567", "name": "slides.pptx", "mimeType": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "size": "80"},
                    {"id": "1ArchFile1234567", "name": "architecture.png", "mimeType": "image/png", "size": "30"},
                ]
            },
        ),
    ]


def test_verify_and_list_folder_uses_oauth_when_no_service_account() -> None:
    svc = GoogleDrivePlaybackService(
        Settings(
            environment="development",
            jwt_secret_key="",
            google_oauth_client_id="fake-cid",
            google_oauth_client_secret="fake-csecret",
            google_oauth_refresh_token="fake-rtoken",
            google_drive_organizer_folder_id="1OrgFolderId12345",
        )
    )
    mock_http = _MockAsyncClient(_folder_responses())
    with (
        patch.object(svc, "_get_oauth_access_token", AsyncMock(return_value="oauth-tok")) as m_oauth,
        patch.object(svc, "_get_access_token", AsyncMock(return_value="sa-tok")) as m_sa,
        patch("app.services.drive_service.httpx.AsyncClient", return_value=mock_http),
    ):
        report = asyncio.run(svc.verify_and_list_folder(VALID_FOLDER_ID))

    m_oauth.assert_awaited_once()
    m_sa.assert_not_awaited()
    assert report["folder_id"] == VALID_FOLDER_ID
    assert report["folder_name"] == "TeamAlpha_Leader_CSE"
    assert report["missing_required"] == []
    assert mock_http.calls[0][2] == {"Authorization": "Bearer oauth-tok"}


def test_verify_and_list_folder_prefers_service_account_when_configured() -> None:
    svc = GoogleDrivePlaybackService(
        Settings(
            environment="development",
            jwt_secret_key="",
            google_service_account_json='{"client_email":"sa@example.iam.gserviceaccount.com","private_key":"fake"}',
            google_oauth_client_id="fake-cid",
            google_oauth_client_secret="fake-csecret",
            google_oauth_refresh_token="fake-rtoken",
        )
    )
    mock_http = _MockAsyncClient(_folder_responses())
    with (
        patch.object(svc, "_get_access_token", AsyncMock(return_value="sa-tok")) as m_sa,
        patch.object(svc, "_get_oauth_access_token", AsyncMock(return_value="oauth-tok")) as m_oauth,
        patch("app.services.drive_service.httpx.AsyncClient", return_value=mock_http),
    ):
        report = asyncio.run(svc.verify_and_list_folder(VALID_FOLDER_ID))

    m_sa.assert_awaited_once()
    m_oauth.assert_not_awaited()
    assert report["folder_id"] == VALID_FOLDER_ID
    assert report["missing_required"] == []
    assert mock_http.calls[0][2] == {"Authorization": "Bearer sa-tok"}


def test_verify_and_list_folder_invalid_id_and_missing_credentials() -> None:
    svc_none = GoogleDrivePlaybackService(
        Settings(
            _env_file=None,
            environment="development",
            jwt_secret_key="",
            google_service_account_json="",
            google_service_account_file="",
            google_oauth_client_id="",
            google_oauth_client_secret="",
            google_oauth_refresh_token="",
        )
    )
    with pytest.raises(HTTPException) as bad_exc:
        asyncio.run(svc_none.verify_and_list_folder("bad"))
    assert bad_exc.value.status_code == 422

    with pytest.raises(HTTPException) as unconf_exc:
        asyncio.run(svc_none.verify_and_list_folder(VALID_FOLDER_ID))
    assert unconf_exc.value.status_code == 503


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
        self._filters: list[tuple[str, object]] = []
        self._limit: int | None = None
        self._op = "select"
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def range(self, *_args, **_kwargs):
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self._op == "insert":
            row = {"id": self._payload.get("id") or str(uuid.uuid4()), **self._payload}
            rows.append(row)
            return SimpleNamespace(data=[dict(row)])
        matched = [
            r
            for r in rows
            if all(
                r.get(c) is val if isinstance(val, bool) else str(r.get(c)) == str(val)
                for c, val in self._filters
            )
        ]
        if self._op == "update":
            for r in matched:
                r.update(self._payload or {})
            return SimpleNamespace(data=[dict(r) for r in matched])
        if self._op == "delete":
            self.store[self.table] = [r for r in rows if r not in matched]
            return SimpleNamespace(data=[dict(r) for r in matched])
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=[dict(r) for r in matched])


class _FakeSupabase:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.store, name)


def _reg_store() -> dict[str, list[dict]]:
    evaluator_profile_id = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"

    return {
        "domains": [
            {"id": DOMAIN_ID, "name": "Healthcare & Life Sciences", "is_active": True}
        ],
        "hackathons": [
            {
                "id": HACK_ID,
                "hackathon_name": "SA-ZVERSE-AI",
                "status": "registration_open",
                "max_team_size": 2,
            }
        ],
        "profiles": [
            {
                "id": LEADER_ID,
                "full_name": "Leader One",
                "account_status": "active",
            },
            {
                "id": evaluator_profile_id,
                "full_name": "Lead Evaluator",
                "account_status": "active",
            },
        ],
        "user_roles": [
            {"user_id": LEADER_ID, "role": "participant"},
            {"user_id": evaluator_profile_id, "role": "evaluator"},
        ],
        "evaluators": [
            {
                "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
                "profile_id": evaluator_profile_id,
                "designation": "Lead Evaluator",
                "organization": "Test Organization",
                "created_at": "2026-01-01T00:00:00Z",
                "updated_at": "2026-01-01T00:00:00Z",
            }
        ],
        "evaluator_assignments": [],
        "participants": [],
        "participant_registrations": [],
        "teams": [],
        "team_members": [],
        "projects": [],
        "project_submissions": [],
        "project_documents": [],
        "project_links": [],
    }


def _reg_payload(drive_folder_url: str | None = None) -> dict:
    project = {
        "project_title": "Folder Test Agent",
        "domain": DOMAIN_ID,
        "problem_statement": "Automated triage workflow",
        "objectives": "Faster response",
        "technologies": "FastAPI, React",
    }
    if drive_folder_url is not None:
        project["drive_folder_url"] = drive_folder_url
    return {
        "team": {
            "team_name": "Team Alpha",
            "team_size": "1",
            "college_name": "Test College",
            "department": "CSE",
            "leader_name": "Leader One",
            "leader_email": "leader@sazverse.dev",
            "leader_phone": "9876543210",
            "members": [],
        },
        "project": project,
    }


def test_registration_with_and_without_drive_folder_url_oauth_only() -> None:
    now = int(time.time())
    tok = jwt.encode(
        {
            "sub": LEADER_ID,
            "email": "leader@sazverse.dev",
            "iss": FAKE_ISSUER,
            "aud": "authenticated",
            "iat": now,
            "exp": now + 3600,
        },
        FAKE_SB_JWT_SECRET,
        algorithm="HS256",
    )
    hdr = {"Authorization": f"Bearer {tok}"}

    oauth_svc = GoogleDrivePlaybackService(
        Settings(
            DRIVE_COPY_ENABLED=True,  # Explicit legacy mode for this folder integration test.
            environment="development",
            jwt_secret_key="",
            google_oauth_client_id="fake-cid",
            google_oauth_client_secret="fake-csecret",
            google_oauth_refresh_token="fake-rtoken",
            google_drive_organizer_folder_id="1OrgFolderId12345",
        )
    )
    app_settings = Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_jwt_audience="authenticated",
        supabase_jwt_secret=FAKE_SB_JWT_SECRET,
    )
    app.dependency_overrides[get_settings] = lambda: app_settings
    try:
        # 1. Invalid drive_folder_url -> 422
        store_bad = _reg_store()
        fake_sb_bad = _FakeSupabase(store_bad)
        with (
            patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb_bad),
            patch("app.routers.participant.get_supabase_client", return_value=fake_sb_bad),
            patch("app.routers.participant.drive_playback_service", oauth_svc),
        ):
            bad_resp = TestClient(app).post(
                "/api/participant/registration",
                headers=hdr,
                json=_reg_payload("https://example.com/not-a-drive-folder"),
            )
        assert bad_resp.status_code == 422

        # 2. Valid drive_folder_url verifies via organizer OAuth and saves folder metadata
        store_with = _reg_store()
        fake_sb_with = _FakeSupabase(store_with)
        mock_http = _MockAsyncClient(_folder_responses())
        with (
            patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb_with),
            patch("app.routers.participant.get_supabase_client", return_value=fake_sb_with),
            patch("app.routers.participant.drive_playback_service", oauth_svc),
            patch.object(oauth_svc, "_get_oauth_access_token", AsyncMock(return_value="oauth-tok")) as m_oauth,
            patch.object(
                oauth_svc,
                "copy_file_to_organizer_folder",
                AsyncMock(
                    return_value={
                        "copiedFileId": "1CopiedDemoVid99",
                        "copiedFileName": "demo_copy.mp4",
                        "copiedFileUrl": "https://drive.google.com/file/d/1CopiedDemoVid99/view",
                        "mimeType": "video/mp4",
                    }
                ),
            ) as m_copy,
            patch("app.services.drive_service.httpx.AsyncClient", return_value=mock_http),
        ):
            ok_with = TestClient(app).post(
                "/api/participant/registration",
                headers=hdr,
                json=_reg_payload(VALID_FOLDER_URL),
            )
        assert ok_with.status_code == 201
        m_oauth.assert_awaited_once()
        m_copy.assert_awaited_once()
        assert m_copy.await_args.args[0] == "1DemoVidFile12345"
        assert store_with["project_submissions"][0]["drive_folder_id"] == VALID_FOLDER_ID
        assert store_with["project_submissions"][0]["drive_folder_url"] == VALID_FOLDER_URL

        # 3. Without drive_folder_url -> succeeds without calling Drive verification
        store_without = _reg_store()
        fake_sb_without = _FakeSupabase(store_without)
        with (
            patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb_without),
            patch("app.routers.participant.get_supabase_client", return_value=fake_sb_without),
            patch("app.routers.participant.drive_playback_service", oauth_svc),
            patch.object(oauth_svc, "verify_and_list_folder", AsyncMock()) as m_verify,
        ):
            ok_without = TestClient(app).post(
                "/api/participant/registration",
                headers=hdr,
                json=_reg_payload(None),
            )
        assert ok_without.status_code == 201
        m_verify.assert_not_awaited()
    finally:
        app.dependency_overrides.clear()
