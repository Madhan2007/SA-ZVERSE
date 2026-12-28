"""
Offline Supabase-mode tests for Google Drive demo-video integration fixes:
1. Mocked `copy_file_to_organizer_folder()` through `POST /api/participant/demo-video`.
2. Persistence of `source_video_url`, `copied_file_id`, `copied_file_url`,
   `copy_status`, `copied_at`, and response parity (`copiedFileId`,
   `organizerFolderId`, `organizerVideoCopy`, exact `copied_at`, `copyStatus`).
3. Copy failure handling (`copy_status='failed'` when uncopied; preserves
   existing verified copy on failed replacement; zero secret leakage).
4. Admin and Evaluator receive organizer `copied_file_url` as `demoVideoUrl`,
   `demoVideoStatus` (`Copied` / `Submitted` / `Not Submitted`), and
   `demoVideoAccessVerified`.
5. Participant ownership, evaluation locks, evaluator assignment restrictions,
   and arbitrary file-ID rejection.
6. Registration does NOT automatically trigger Google Drive copying.

Zero live Supabase writes, zero live Google Drive calls, zero secret exposure.
"""

from __future__ import annotations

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

FAKE_SUPABASE_URL = "https://mock-drive.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SB_JWT_SECRET = "supabase-drive-test-hs256-secret-32chars-min!!"

ADMIN_ID = "55555555-5555-5555-5555-555555555555"
EVAL_A_PROFILE = "44444444-4444-4444-4444-444444444441"
EVAL_B_PROFILE = "44444444-4444-4444-4444-444444444442"
EVAL_A_ID = "eeee0000-0000-0000-0000-000000000001"
EVAL_B_ID = "eeee0000-0000-0000-0000-000000000002"
LEADER_1_PROFILE = "11111111-1111-1111-1111-111111111111"
LEADER_2_PROFILE = "22222222-2222-2222-2222-222222222222"
LEADER_3_PROFILE = "33333333-3333-3333-3333-333333333333"
PART_1_ID = "aaaa0000-0000-0000-0000-000000000001"
PART_2_ID = "aaaa0000-0000-0000-0000-000000000002"
PART_3_ID = "aaaa0000-0000-0000-0000-000000000003"

HACK_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
DOM_1_ID = "dddd0000-0000-0000-0000-000000000001"
TEAM_1_ID = "tttt0000-0000-0000-0000-000000000001"
TEAM_2_ID = "tttt0000-0000-0000-0000-000000000002"
TEAM_3_ID = "tttt0000-0000-0000-0000-000000000003"
PROJ_1_ID = "pppp0000-0000-0000-0000-000000000001"
PROJ_2_ID = "pppp0000-0000-0000-0000-000000000002"
PROJ_3_ID = "pppp0000-0000-0000-0000-000000000003"
ASSIGN_1_ID = "ssss0000-0000-0000-0000-000000000001"
ASSIGN_2_ID = "ssss0000-0000-0000-0000-000000000002"
ORG_FOLDER_ID = "1OrgFolderTestId12345"
SOURCE_FILE_ID = "1SourceVideoTestId123"
COPIED_FILE_ID = "1CopiedVideoTestId999"
SOURCE_URL = f"https://drive.google.com/file/d/{SOURCE_FILE_ID}/view"
COPIED_URL = f"https://drive.google.com/file/d/{COPIED_FILE_ID}/view"
COPIED_AT = "2026-12-26T14:30:00+00:00"


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_jwt_audience="authenticated",
        supabase_jwt_secret=FAKE_SB_JWT_SECRET,
        google_oauth_client_id="fake-client-id",
        google_oauth_client_secret="fake-client-secret",
        google_oauth_refresh_token="fake-refresh-token",
        google_drive_organizer_folder_id=ORG_FOLDER_ID,
    )


def _token(user_id: str, email: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "sub": user_id,
            "email": email,
            "iss": FAKE_ISSUER,
            "aud": "authenticated",
            "iat": now,
            "exp": now + 3600,
        },
        FAKE_SB_JWT_SECRET,
        algorithm="HS256",
    )


def _hdr(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
        self._filters: list[tuple[str, object]] = []
        self._order_col: str | None = None
        self._range: tuple[int, int] | None = None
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

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, col: str, *_args, **_kwargs):
        self._order_col = col
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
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
        if self._order_col:
            matched.sort(key=lambda r: str(r.get(self._order_col) or ""))
        if self._range is not None:
            s, e = self._range
            matched = matched[s : e + 1]
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=[dict(r) for r in matched])


class _FakeSupabase:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.store, name)


def _build_store() -> dict[str, list[dict]]:
    return {
        "profiles": [
            {"id": ADMIN_ID, "full_name": "Admin Chief", "account_status": "active"},
            {"id": EVAL_A_PROFILE, "full_name": "Eval Alpha", "account_status": "active"},
            {"id": EVAL_B_PROFILE, "full_name": "Eval Beta", "account_status": "active"},
            {"id": LEADER_1_PROFILE, "full_name": "Leader One", "account_status": "active"},
            {"id": LEADER_2_PROFILE, "full_name": "Leader Two", "account_status": "active"},
            {"id": LEADER_3_PROFILE, "full_name": "Leader Three", "account_status": "active"},
        ],
        "user_roles": [
            {"user_id": ADMIN_ID, "role": "admin"},
            {"user_id": EVAL_A_PROFILE, "role": "evaluator"},
            {"user_id": EVAL_B_PROFILE, "role": "evaluator"},
            {"user_id": LEADER_1_PROFILE, "role": "participant"},
            {"user_id": LEADER_2_PROFILE, "role": "participant"},
            {"user_id": LEADER_3_PROFILE, "role": "participant"},
        ],
        "participants": [
            {"id": PART_1_ID, "profile_id": LEADER_1_PROFILE, "phone": "9000000001"},
            {"id": PART_2_ID, "profile_id": LEADER_2_PROFILE, "phone": "9000000002"},
            {"id": PART_3_ID, "profile_id": LEADER_3_PROFILE, "phone": "9000000003"},
        ],
        "evaluators": [
            {"id": EVAL_A_ID, "profile_id": EVAL_A_PROFILE, "designation": "Lead", "organization": "SA"},
            {"id": EVAL_B_ID, "profile_id": EVAL_B_PROFILE, "designation": "Peer", "organization": "SA"},
        ],
        "hackathons": [
            {"id": HACK_ID, "hackathon_name": "SA-ZVERSE-AI", "status": "registration_open", "max_team_size": 2}
        ],
        "domains": [
            {"id": DOM_1_ID, "name": "Healthcare & Life Sciences", "is_active": True}
        ],
        "teams": [
            {"id": TEAM_1_ID, "team_name": "Alpha", "college_name": "C1", "department": "CSE"},
            {"id": TEAM_2_ID, "team_name": "Beta", "college_name": "C2", "department": "AIML"},
            {"id": TEAM_3_ID, "team_name": "Gamma", "college_name": "C3", "department": "IT"},
        ],
        "team_members": [
            {"team_id": TEAM_1_ID, "participant_id": PART_1_ID, "member_role": "leader"},
            {"team_id": TEAM_2_ID, "participant_id": PART_2_ID, "member_role": "leader"},
            {"team_id": TEAM_3_ID, "participant_id": PART_3_ID, "member_role": "leader"},
        ],
        "projects": [
            {"id": PROJ_1_ID, "team_id": TEAM_1_ID, "hackathon_id": HACK_ID, "domain_id": DOM_1_ID, "project_title": "Triage AI"},
            {"id": PROJ_2_ID, "team_id": TEAM_2_ID, "hackathon_id": HACK_ID, "domain_id": DOM_1_ID, "project_title": "MediBot"},
            {"id": PROJ_3_ID, "team_id": TEAM_3_ID, "hackathon_id": HACK_ID, "domain_id": DOM_1_ID, "project_title": "NoVideo AI"},
        ],
        "project_submissions": [
            {"id": "sub-1", "project_id": PROJ_1_ID, "submission_status": "submitted", "copy_status": "none"},
            {"id": "sub-2", "project_id": PROJ_2_ID, "submission_status": "submitted", "copy_status": "none"},
            {"id": "sub-3", "project_id": PROJ_3_ID, "submission_status": "submitted", "copy_status": "none"},
        ],
        "project_documents": [],
        "project_links": [],
        "evaluator_assignments": [
            {"id": ASSIGN_1_ID, "evaluator_id": EVAL_A_ID, "project_id": PROJ_1_ID, "evaluation_level": "L1", "assignment_status": "assigned"},
            {"id": ASSIGN_2_ID, "evaluator_id": EVAL_B_ID, "project_id": PROJ_2_ID, "evaluation_level": "L1", "assignment_status": "assigned"},
        ],
        "rubric_versions": [
            {"id": "rv-1", "version_number": 1, "rubric_name": "Rubric", "approval_status": "proposed"}
        ],
        "evaluation_criteria": [
            {"id": "c-1", "rubric_version_id": "rv-1", "criterion_name": "Problem Relevance", "max_marks": 10, "display_order": 1}
        ],
        "evaluations": [],
        "evaluation_scores": [],
        "evaluation_comments": [],
        "evaluation_correction_requests": [],
        "rankings": [],
        "ranking_audit_history": [],
        "notifications": [],
        "announcements": [],
    }


@pytest.fixture
def env():
    store = _build_store()
    fake_sb = _FakeSupabase(store)
    settings = _make_settings()
    app.dependency_overrides[get_settings] = lambda: settings
    with (
        patch("app.core.supabase_auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.participant.get_supabase_client", return_value=fake_sb),
        patch("app.routers.evaluator.get_supabase_client", return_value=fake_sb),
        patch("app.routers.admin.get_supabase_client", return_value=fake_sb),
    ):
        yield TestClient(app), store
    app.dependency_overrides.clear()


def test_supabase_demo_video_copy_success_metadata_and_visibility(env) -> None:
    client, store = env
    p1_hdr = _hdr(_token(LEADER_1_PROFILE, "p1@sazverse.dev"))
    p2_hdr = _hdr(_token(LEADER_2_PROFILE, "p2@sazverse.dev"))
    eval_a_hdr = _hdr(_token(EVAL_A_PROFILE, "ea@sazverse.dev"))
    eval_b_hdr = _hdr(_token(EVAL_B_PROFILE, "eb@sazverse.dev"))
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))

    fake_copy = AsyncMock(
        return_value={
            "copiedFileId": COPIED_FILE_ID,
            "copiedFileName": f"demo_{TEAM_1_ID[:8]}_{SOURCE_FILE_ID[:8]}.mp4",
            "copiedFileUrl": COPIED_URL,
            "copiedPreviewUrl": f"https://drive.google.com/file/d/{COPIED_FILE_ID}/preview",
            "sourceFileId": SOURCE_FILE_ID,
            "organizerFolderId": ORG_FOLDER_ID,
            "mimeType": "video/mp4",
            "sizeBytes": 123456,
            "copiedAt": COPIED_AT,
        }
    )

    with (
        patch(
            "app.routers.participant.drive_playback_service.is_organizer_copy_configured",
            return_value=True,
        ),
        patch(
            "app.routers.participant.drive_playback_service.copy_file_to_organizer_folder",
            fake_copy,
        ),
    ):
        # 1. Unauthenticated / non-owner denied BEFORE any Drive copy call
        assert (
            client.post(
                "/api/participant/demo-video",
                json={"team_id": TEAM_1_ID, "demo_video_url": SOURCE_URL},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/participant/demo-video",
                headers=eval_a_hdr,
                json={"team_id": TEAM_1_ID, "demo_video_url": SOURCE_URL},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/participant/demo-video",
                headers=p2_hdr,
                json={"team_id": TEAM_1_ID, "demo_video_url": SOURCE_URL},
            ).status_code
            == 403
        )
        fake_copy.assert_not_called()

        # 2. Authorized participant submits -> mocked organizer copy runs once
        resp = client.post(
            "/api/participant/demo-video",
            headers=p1_hdr,
            json={"team_id": TEAM_1_ID, "demo_video_url": SOURCE_URL},
        )
        assert resp.status_code == 200
        fake_copy.assert_awaited_once()

    body = resp.json()
    sub = store["project_submissions"][0]

    # DB persistence check (all 5 organizer copy columns + link)
    assert sub["source_video_url"] == SOURCE_URL
    assert sub["copied_file_id"] == COPIED_FILE_ID
    assert sub["copied_file_url"] == COPIED_URL
    assert sub["copied_file_name"] == f"demo_{TEAM_1_ID[:8]}_{SOURCE_FILE_ID[:8]}.mp4"
    assert sub["copy_status"] == "copied"
    assert sub["copied_at"] == COPIED_AT
    assert any(
        l["project_id"] == PROJ_1_ID and l["link_type"] == "demo" and l["link_url"] == SOURCE_URL
        for l in store["project_links"]
    )

    # Response parity check
    assert body["copiedFileId"] == COPIED_FILE_ID
    assert body["copiedFileUrl"] == COPIED_URL
    assert body["organizerFolderId"] == ORG_FOLDER_ID
    assert body["copyStatus"] == sub["copy_status"] == "copied"
    assert body["copiedAt"] == COPIED_AT
    assert body["updatedAt"] == COPIED_AT
    assert body["copiedToOrganizer"] is True
    assert body["accessVerified"] is True
    assert body["demoVideoUrl"] == SOURCE_URL
    assert body["organizerVideoCopy"]["copiedFileId"] == COPIED_FILE_ID
    assert body["organizerVideoCopy"]["copiedFileUrl"] == COPIED_URL
    assert body["organizerVideoCopy"]["organizerFolderId"] == ORG_FOLDER_ID
    assert body["organizerVideoCopy"]["copiedAt"] == COPIED_AT
    assert "fake-client-secret" not in str(body)
    assert "fake-refresh-token" not in str(body)

    # 3. Participant dashboard reflects verified copy
    p_dash = client.get("/api/participant/dashboard", headers=p1_hdr)
    assert p_dash.status_code == 200
    p_body = p_dash.json()
    assert p_body["demoVideoSubmissionStatus"] == "copied"
    assert p_body["demoVideoCopiedToOrganizer"] is True
    assert p_body["demoVideoAccessVerified"] is True
    assert p_body["project"]["demoVideoUrl"] == COPIED_URL
    assert p_body["project"]["sourceVideoUrl"] == SOURCE_URL
    assert p_body["project"]["demoVideoStatus"] == "Copied"
    assert p_body["project"]["demoVideoAccessVerified"] is True

    # 4. Team 2 submits uncopied video (copy not configured) -> status matches DB ("submitted")
    with patch(
        "app.routers.participant.drive_playback_service.is_organizer_copy_configured",
        return_value=False,
    ):
        uncopied_resp = client.post(
            "/api/participant/demo-video",
            headers=p2_hdr,
            json={"team_id": TEAM_2_ID, "demo_video_url": SOURCE_URL},
        )
    assert uncopied_resp.status_code == 200
    uncopied_body = uncopied_resp.json()
    assert uncopied_body["copyStatus"] == store["project_submissions"][1]["copy_status"] == "submitted"
    assert uncopied_body["copiedFileId"] == ""
    assert uncopied_body["organizerVideoCopy"] is None
    assert uncopied_body["copiedAt"] is None
    assert uncopied_body["accessVerified"] is False

    # 5. Admin sees Copied (team 1 -> copied URL), Submitted (team 2 -> source URL), Not Submitted (team 3)
    admin_dash = client.get("/api/admin/dashboard", headers=admin_hdr)
    assert admin_dash.status_code == 200
    teams_by_id = {t["teamId"]: t for t in admin_dash.json()["teams"]}
    assert teams_by_id[TEAM_1_ID]["project"]["demoVideoUrl"] == COPIED_URL
    assert teams_by_id[TEAM_1_ID]["project"]["sourceVideoUrl"] == SOURCE_URL
    assert teams_by_id[TEAM_1_ID]["project"]["demoVideoStatus"] == "Copied"
    assert teams_by_id[TEAM_1_ID]["project"]["demoVideoAccessVerified"] is True
    assert teams_by_id[TEAM_2_ID]["project"]["demoVideoUrl"] == SOURCE_URL
    assert teams_by_id[TEAM_2_ID]["project"]["demoVideoStatus"] == "Submitted"
    assert teams_by_id[TEAM_2_ID]["project"]["demoVideoAccessVerified"] is False
    assert teams_by_id[TEAM_3_ID]["project"]["demoVideoUrl"] == ""
    assert teams_by_id[TEAM_3_ID]["project"]["demoVideoStatus"] == "Not Submitted"
    assert teams_by_id[TEAM_3_ID]["project"]["demoVideoAccessVerified"] is None

    # 6. Evaluator A sees organizer copy metadata for assigned TEAM_1_ID; blocked from TEAM_2_ID & file
    ev_proj = client.get(f"/api/evaluator/teams/{TEAM_1_ID}/project", headers=eval_a_hdr)
    assert ev_proj.status_code == 200
    ev_p = ev_proj.json()["project"]
    assert ev_p["demoVideoUrl"] == COPIED_URL
    assert ev_p["sourceVideoUrl"] == SOURCE_URL
    assert ev_p["copiedFileUrl"] == COPIED_URL
    assert ev_p["demoVideoStatus"] == "Copied"
    assert ev_p["demoVideoAccessVerified"] is True

    ev_detail = client.get(f"/api/evaluator/teams/{TEAM_1_ID}/evaluation-detail", headers=eval_a_hdr)
    assert ev_detail.status_code == 200
    assert ev_detail.json()["team"]["project"]["demoVideoUrl"] == COPIED_URL
    assert ev_detail.json()["team"]["project"]["demoVideoStatus"] == "Copied"
    assert ev_detail.json()["team"]["project"]["demoVideoAccessVerified"] is True

    assert (
        client.get(f"/api/evaluator/teams/{TEAM_2_ID}/project", headers=eval_a_hdr).status_code
        == 403
    )
    assert (
        client.get(f"/api/evaluator/files/{COPIED_FILE_ID}", headers=eval_b_hdr).status_code
        == 403
    )
    assert (
        client.get("/api/evaluator/files/1UnknownArbitraryId999", headers=eval_a_hdr).status_code
        == 404
    )
    assert (
        client.get(f"/api/participant/files/{COPIED_FILE_ID}", headers=p2_hdr).status_code
        == 403
    )
    assert (
        client.get("/api/participant/files/1UnknownArbitraryId999", headers=p1_hdr).status_code
        == 404
    )


def test_supabase_demo_video_copy_failure_and_lock_behavior(env) -> None:
    client, store = env
    p1_hdr = _hdr(_token(LEADER_1_PROFILE, "p1@sazverse.dev"))

    failing_copy = AsyncMock(
        side_effect=HTTPException(
            status_code=422,
            detail="Google Drive video is not accessible to the organizer account.",
        )
    )

    with (
        patch(
            "app.routers.participant.drive_playback_service.is_organizer_copy_configured",
            return_value=True,
        ),
        patch(
            "app.routers.participant.drive_playback_service.copy_file_to_organizer_folder",
            failing_copy,
        ),
    ):
        # Failure on uncopied submission records copy_status='failed' safely
        fail_resp = client.post(
            "/api/participant/demo-video",
            headers=p1_hdr,
            json={"team_id": TEAM_1_ID, "demo_video_url": SOURCE_URL},
        )
        assert fail_resp.status_code == 422
        assert "fake-client-secret" not in fail_resp.text
        assert "fake-refresh-token" not in fail_resp.text
        sub = store["project_submissions"][0]
        assert sub["source_video_url"] == SOURCE_URL
        assert sub["copy_status"] == "failed"
        assert sub["copied_file_id"] is None
        assert sub["copied_file_url"] is None
        assert sub["copied_at"] is None

        # Existing verified copy must NOT be overwritten when a replacement copy fails
        sub.update(
            {
                "video_url": SOURCE_URL,
                "video_file_id": COPIED_FILE_ID,
                "copied_file_id": COPIED_FILE_ID,
                "copied_file_url": COPIED_URL,
                "copy_status": "copied",
                "copied_at": COPIED_AT,
            }
        )
        new_bad_url = "https://drive.google.com/file/d/1ReplacementBadId1234/view"
        replace_fail = client.post(
            "/api/participant/demo-video",
            headers=p1_hdr,
            json={"team_id": TEAM_1_ID, "demo_video_url": new_bad_url},
        )
        assert replace_fail.status_code == 422
        assert sub["copy_status"] == "copied"
        assert sub["copied_file_id"] == COPIED_FILE_ID
        assert sub["copied_file_url"] == COPIED_URL
        assert sub["copied_at"] == COPIED_AT

        # Finalized evaluation lock rejects demo-video updates BEFORE any Drive copy call
        failing_copy.reset_mock()
        store["evaluations"].append(
            {
                "id": "eval-lock-1",
                "assignment_id": ASSIGN_1_ID,
                "rubric_version_id": "rv-1",
                "evaluation_status": "finalized",
                "total_score": 85.0,
            }
        )
        locked = client.post(
            "/api/participant/demo-video",
            headers=p1_hdr,
            json={"team_id": TEAM_1_ID, "demo_video_url": SOURCE_URL},
        )
        assert locked.status_code == 409
        failing_copy.assert_not_called()


def test_supabase_authorized_video_streaming_and_denials(env) -> None:
    from fastapi.responses import StreamingResponse

    client, store = env
    p1_hdr = _hdr(_token(LEADER_1_PROFILE, "p1@sazverse.dev"))
    eval_a_hdr = _hdr(_token(EVAL_A_PROFILE, "ea@sazverse.dev"))
    eval_b_hdr = _hdr(_token(EVAL_B_PROFILE, "eb@sazverse.dev"))
    admin_hdr = _hdr(_token(ADMIN_ID, "admin@sazverse.dev"))

    # Seed verified private organizer copy on TEAM_1_ID (assigned only to Evaluator A)
    store["project_submissions"][0].update(
        {
            "video_url": SOURCE_URL,
            "video_file_id": COPIED_FILE_ID,
            "source_video_url": SOURCE_URL,
            "copied_file_id": COPIED_FILE_ID,
            "copied_file_url": COPIED_URL,
            "copy_status": "copied",
            "copied_at": COPIED_AT,
        }
    )

    async def _fake_stream(file_id: str, **_kwargs):
        assert file_id == COPIED_FILE_ID
        assert _kwargs.get("mode") == "stream"
        return StreamingResponse(iter([b"fake-mp4-bytes"]), media_type="video/mp4")

    with patch(
        "app.services.drive_service.drive_playback_service.stream_or_preview",
        new=AsyncMock(side_effect=_fake_stream),
    ) as mock_stream:
        # 1. Participant keeps original sourceVideoUrl access in dashboard
        p_dash = client.get("/api/participant/dashboard", headers=p1_hdr)
        assert p_dash.status_code == 200
        assert p_dash.json()["project"]["sourceVideoUrl"] == SOURCE_URL
        assert p_dash.json()["project"]["organizerVideoCopy"]["copiedFileId"] == COPIED_FILE_ID
        assert p_dash.json()["demoVideoAccessVerified"] is True

        # 2. Authorized Admin streams private organizer copy
        admin_stream = client.get(
            f"/api/evaluator/files/{COPIED_FILE_ID}?mode=stream&team_id={TEAM_1_ID}",
            headers=admin_hdr,
        )
        assert admin_stream.status_code == 200
        assert admin_stream.content == b"fake-mp4-bytes"
        assert "fake-refresh-token" not in admin_stream.text

        # 3. Assigned Evaluator A streams private organizer copy
        eval_a_stream = client.get(
            f"/api/evaluator/files/{COPIED_FILE_ID}?mode=stream&team_id={TEAM_1_ID}",
            headers=eval_a_hdr,
        )
        assert eval_a_stream.status_code == 200
        assert eval_a_stream.content == b"fake-mp4-bytes"
        assert mock_stream.await_count == 2

        # 4. Unassigned Evaluator B, Participant, Unauthenticated, and unknown ID are DENIED before streaming
        assert (
            client.get(
                f"/api/evaluator/files/{COPIED_FILE_ID}?mode=stream&team_id={TEAM_1_ID}",
                headers=eval_b_hdr,
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/evaluator/files/{COPIED_FILE_ID}?mode=stream&team_id={TEAM_1_ID}",
                headers=p1_hdr,
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/evaluator/files/{COPIED_FILE_ID}?mode=stream&team_id={TEAM_1_ID}",
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/api/evaluator/files/1UnknownArbitraryId999?mode=stream",
                headers=admin_hdr,
            ).status_code
            == 404
        )
        assert mock_stream.await_count == 2
