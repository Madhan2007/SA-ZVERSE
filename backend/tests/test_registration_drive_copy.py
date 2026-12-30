"""
Offline tests for automatic Google Drive organizer copy during registration,
deduplication of concurrent/repeat copies, safe retry after failure, and
finalized-evaluation lock preservation.

Zero live Supabase writes, zero live Google Drive calls, zero secret exposure.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.auth import get_current_user
from app.core.config import Settings, get_settings
from app.main import app
from app.routers import participant as participant_router

PART_ID = "11111111-1111-1111-1111-111111111111"
EVAL_RECORD_ID = "66666666-6666-6666-6666-666666666666"
DOMAIN_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
HACK_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
ORG_FOLDER_ID = "1OrgFolderCopyTest123"
SOURCE_FILE_ID = "1SourceMp4FileId12345"
SOURCE_URL = f"https://drive.google.com/file/d/{SOURCE_FILE_ID}/view?usp=sharing"
COPIED_FILE_ID = "1CopiedMp4FileId99999"
COPIED_URL = f"https://drive.google.com/file/d/{COPIED_FILE_ID}/view?usp=drivesdk"


def _settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url="https://mock-copy.supabase.co",
        supabase_service_role_key="fake-service-role-key",
        google_oauth_client_id="fake-client-id",
        google_oauth_client_secret="fake-client-secret",
        google_oauth_refresh_token="fake-refresh-token",
        google_drive_organizer_folder_id=ORG_FOLDER_ID,
    )


class _MemQuery:
    def __init__(self, store: dict[str, list[dict]], table: str) -> None:
        self.store = store
        self.table = table
        self._filters: list[tuple[str, object]] = []
        self._limit: int | None = None
        self._op = "select"
        self._payload = None

    def select(self, *_a, **_k):
        self._op = "select"
        return self

    def insert(self, payload: dict):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, *_a, **_k):
        return self

    def range(self, start: int, end: int):
        self._limit = end + 1
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def execute(self):
        rows = self.store.setdefault(self.table, [])
        if self._op == "insert":
            rec = {"id": self._payload.get("id") or str(uuid.uuid4()), **(self._payload or {})}
            rows.append(rec)
            return SimpleNamespace(data=[rec])
        matched = [r for r in rows if all(str(r.get(c)) == str(v) for c, v in self._filters)]
        if self._op == "update":
            for r in matched:
                r.update(self._payload or {})
            return SimpleNamespace(data=matched)
        if self._op == "delete":
            self.store[self.table] = [r for r in rows if r not in matched]
            return SimpleNamespace(data=matched)
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class _MemSB:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _MemQuery:
        return _MemQuery(self.store, name)


def _base_store() -> dict[str, list[dict]]:
    return {
        "domains": [{"id": DOMAIN_ID, "name": "Healthcare AI", "description": "AI", "is_active": True}],
        "hackathons": [{"id": HACK_ID, "hackathon_name": "SA-ZVERSE-AI", "status": "registration_open", "max_team_size": 2}],
        "profiles": [{"id": PART_ID, "full_name": "Participant One", "account_status": "active", "accepted_terms": True}],
        "evaluators": [{"id": EVAL_RECORD_ID, "profile_id": "eval-prof", "designation": "Lead Evaluator", "organization": "SAEC"}],
        "evaluator_assignments": [],
        "participants": [],
        "participant_registrations": [],
        "teams": [],
        "team_members": [],
        "projects": [],
        "project_submissions": [],
        "project_links": [],
        "project_documents": [],
        "evaluations": [],
    }


def _reg_payload() -> dict:
    return {
        "team": {
            "teamName": "Copy Test Team",
            "teamSize": 1,
            "collegeName": "SAEC",
            "department": "CSE",
            "leaderName": "Participant One",
            "leaderEmail": "part@sazverse.dev",
            "leaderPhone": "9999999999",
            "members": [],
        },
        "project": {
            "projectTitle": "Drive Copy Project",
            "domain": DOMAIN_ID,
            "problemStatement": "Automate organizer copy.",
            "objectives": "Copy safely.",
            "technologies": "FastAPI, Drive",
            "githubUrl": "https://github.com/sazverse/demo",
            "demoVideoUrl": SOURCE_URL,
        },
    }


def _copied_result() -> dict:
    return {
        "copiedFileId": COPIED_FILE_ID,
        "copiedFileName": "demo_copy.mp4",
        "copiedFileUrl": COPIED_URL,
        "organizerFolderId": ORG_FOLDER_ID,
        "mimeType": "video/mp4",
        "sizeBytes": 1024000,
        "copiedAt": "2026-12-28T07:00:00+00:00",
    }


@pytest.fixture
def copy_env():
    store = _base_store()
    sb = _MemSB(store)
    app.dependency_overrides[get_settings] = _settings
    app.dependency_overrides[get_current_user] = lambda: {
        "id": PART_ID,
        "role": "participant",
        "roles": ["participant"],
        "email": "part@sazverse.dev",
        "full_name": "Participant One",
    }
    client = TestClient(app)
    with patch("app.routers.participant.get_supabase_client", return_value=sb):
        yield client, store
    app.dependency_overrides.clear()


def test_registration_auto_copies_video_and_deduplicates_repeat_submission(copy_env):
    client, store = copy_env
    mock_copy = AsyncMock(return_value=_copied_result())

    with (
        patch.object(participant_router.drive_playback_service, "is_organizer_copy_configured", return_value=True),
        patch.object(participant_router.drive_playback_service, "get_organizer_folder_id", return_value=ORG_FOLDER_ID),
        patch.object(participant_router.drive_playback_service, "copy_file_to_organizer_folder", new=mock_copy),
    ):
        reg = client.post("/api/participant/registration", json=_reg_payload())
        assert reg.status_code == 201, reg.text
        body = reg.json()
        assert body["copyStatus"] == "copied"
        assert body["copiedToOrganizer"] is True
        assert body["copiedFileId"] == COPIED_FILE_ID
        assert mock_copy.call_count == 1

        # Repeating POST /api/participant/demo-video with the same Drive file skips copying
        repeat = client.post(
            "/api/participant/demo-video",
            json={"demo_video_url": SOURCE_URL, "team_id": body["teamId"]},
        )
        assert repeat.status_code == 200, repeat.text
        assert repeat.json()["copyStatus"] == "copied"
        assert repeat.json()["duplicateSkipped"] is True
        assert mock_copy.call_count == 1  # NO duplicate organizer copy!

    assert store["project_submissions"][0]["copy_status"] == "copied"
    assert store["project_submissions"][0]["copied_file_id"] == COPIED_FILE_ID


def test_registration_succeeds_when_copy_fails_and_retry_recovers(copy_env):
    client, store = copy_env
    failing_copy = AsyncMock(side_effect=HTTPException(status_code=422, detail="File not shared with Viewer access."))

    with (
        patch.object(participant_router.drive_playback_service, "is_organizer_copy_configured", return_value=True),
        patch.object(participant_router.drive_playback_service, "copy_file_to_organizer_folder", new=failing_copy),
    ):
        reg = client.post("/api/participant/registration", json=_reg_payload())
        assert reg.status_code == 201, reg.text
        body = reg.json()
        assert body["copyStatus"] == "failed"
        assert body["copiedToOrganizer"] is False
        assert "not shared" in body["demoVideoCopyError"].lower()
        assert store["project_submissions"][0]["copy_status"] == "failed"

    # Safe retry succeeds after participant fixes sharing permissions
    success_copy = AsyncMock(return_value=_copied_result())
    with (
        patch.object(participant_router.drive_playback_service, "is_organizer_copy_configured", return_value=True),
        patch.object(participant_router.drive_playback_service, "copy_file_to_organizer_folder", new=success_copy),
    ):
        retry = client.post(
            "/api/participant/demo-video",
            json={"demo_video_url": SOURCE_URL, "team_id": body["teamId"]},
        )
        assert retry.status_code == 200, retry.text
        assert retry.json()["copyStatus"] == "copied"
        assert retry.json()["copiedFileId"] == COPIED_FILE_ID
        assert success_copy.call_count == 1


def test_finalized_evaluation_still_blocks_demo_video_retry(copy_env):
    client, store = copy_env
    failing_copy = AsyncMock(side_effect=HTTPException(status_code=422, detail="Share error."))

    with (
        patch.object(participant_router.drive_playback_service, "is_organizer_copy_configured", return_value=True),
        patch.object(participant_router.drive_playback_service, "copy_file_to_organizer_folder", new=failing_copy),
    ):
        reg = client.post("/api/participant/registration", json=_reg_payload())
        assert reg.status_code == 201
        team_id = reg.json()["teamId"]

    # Mark the auto-created L1 assignment as finalized
    l1 = next(a for a in store["evaluator_assignments"] if a["evaluation_level"] == "L1")
    store["evaluations"].append(
        {"id": "eval-fin-1", "assignment_id": l1["id"], "evaluation_status": "finalized"}
    )

    never_called = AsyncMock(return_value=_copied_result())
    with (
        patch.object(participant_router.drive_playback_service, "is_organizer_copy_configured", return_value=True),
        patch.object(participant_router.drive_playback_service, "copy_file_to_organizer_folder", new=never_called),
    ):
        blocked = client.post(
            "/api/participant/demo-video",
            json={"demo_video_url": SOURCE_URL, "team_id": team_id},
        )
        assert blocked.status_code == 409
        assert never_called.call_count == 0


def test_link_submission_does_not_use_installed_credentials(copy_env, monkeypatch):
    client, store = copy_env
    svc = participant_router.drive_playback_service
    monkeypatch.setattr(svc, "has_oauth_credentials", lambda: True)
    monkeypatch.setattr(svc, "get_organizer_folder_id", lambda: ORG_FOLDER_ID)
    copy = AsyncMock(side_effect=AssertionError("No copy expected"))
    monkeypatch.setattr(svc, "copy_file_to_organizer_folder", copy)
    assert not svc.is_organizer_copy_configured()
    reg = client.post("/api/participant/registration", json=_reg_payload())
    assert reg.status_code == 201, reg.text
    sub = store["project_submissions"][0]
    assert sub["source_video_url"] == SOURCE_URL
    assert sub["copy_status"] == "submitted"
    assert not sub.get("copied_file_id")
    copy.assert_not_called()


@pytest.mark.parametrize("phase", ["submitted", "under_review", "evaluated"])
def test_locked_submission_rejects_link_replacement(copy_env, phase):
    client, store = copy_env
    registration = client.post("/api/participant/registration", json=_reg_payload())
    assert registration.status_code == 201
    row = store["project_submissions"][0]
    row["submission_status"] = phase
    saved = row.copy()
    links = [item.copy() for item in store["project_links"]]
    response = client.post("/api/participant/demo-video", json={
        "team_id": registration.json()["teamId"],
        "demo_video_url": "https://drive.google.com/file/d/SecondSample12345/view",
    })
    assert response.status_code == 409
    assert row == saved
    assert store["project_links"] == links


@pytest.fixture
def hosted_files(copy_env, monkeypatch):
    import httpx
    from unittest.mock import MagicMock

    client, store = copy_env
    settings = _settings()
    settings.allow_local_uploads = False
    app.dependency_overrides[get_settings] = lambda: settings
    storage = MagicMock()
    monkeypatch.setattr(_MemSB, "storage", storage, raising=False)
    storage.from_.return_value.info.return_value = {"metadata": {"size": 1234}}
    probe = {"size": 99_999_999, "mime": "video/mp4", "status": 206}

    def respond(request):
        assert request.url.host == "drive.usercontent.google.com"
        assert request.url.params["id"] == SOURCE_FILE_ID
        assert request.headers["Range"] == "bytes=0-11"
        return httpx.Response(probe["status"], headers={
            "Content-Range": f"bytes 0-11/{probe['size']}",
            "Content-Type": probe["mime"],
            "Content-Disposition": 'attachment; filename="test.mp4"',
        }, content=b"\x00\x00\x00\x18ftypmp42")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(respond), **kwargs))
    payload = _reg_payload()
    payload["project"]["documentation"] = [{
        "url": "/api/participant/files/sb-" + "a"*32 + "_report.docx"
    }]
    return client, store, payload, probe, storage


@pytest.mark.parametrize("change,expected", [
    ({"size": 100_000_000}, 413), ({"size": 100_000_001}, 413),
    ({"size": "*"}, 422), ({"mime": "application/pdf"}, 422),
    ({"status": 403}, 422), ({"status": 503}, 503),
])
def test_hosted_drive_rejection_before_writes(hosted_files, change, expected):
    client, store, payload, probe, _ = hosted_files
    probe.update(change)
    payload["project"]["sizeBytes"] = 1
    assert client.post("/api/participant/registration", json=payload).status_code == expected
    assert not store["teams"] and not store["project_submissions"]


def test_hosted_requires_both_files_and_real_storage(hosted_files):
    client, store, payload, _, storage = hosted_files
    for field in ("documentation", "demoVideoUrl"):
        value = payload["project"].pop(field)
        assert client.post("/api/participant/registration", json=payload).status_code == 422
        payload["project"][field] = value
    storage.from_.return_value.info.side_effect = RuntimeError("missing")
    assert client.post("/api/participant/registration", json=payload).status_code == 422
    assert not store["teams"]


def test_hosted_valid_pair_and_draft_recheck(hosted_files):
    client, store, payload, probe, _ = hosted_files
    review = client.post("/api/participant/demo-video/verify", json={"demoVideoUrl": SOURCE_URL})
    assert review.json() == {"sizeBytes": 99_999_999}
    assert not store["teams"]
    reg = client.post("/api/participant/registration", json=payload)
    assert reg.status_code == 201, reg.text
    sub = store["project_submissions"][0]
    assert sub["submission_status"] == "submitted"
    sub["submission_status"] = "draft"
    probe["size"] = 100_000_000
    target = {"team_id": reg.json()["teamId"]}
    assert client.post("/api/participant/submit", json=target).status_code == 413
    assert client.post("/api/participant/demo-video", json={
        **target, "demo_video_url": SOURCE_URL
    }).status_code == 413
    assert sub["submission_status"] == "draft"
    probe["size"] = 99_999_999
    assert client.post("/api/participant/submit", json=target).status_code == 200


@pytest.mark.parametrize("filename", [
    "JARVIS Local AI Assistant Architecture.docx", "report.pdf", "specs.pptx",
    "diagram.png", "project.zip", "README", "sample.html",
])
def test_document_upload_registration_and_download(hosted_files, filename):
    client, store, payload, _, storage = hosted_files
    content = b"sample project documentation"
    bucket = storage.from_.return_value
    bucket.info.side_effect = AttributeError("no info endpoint")
    bucket.download.return_value = content
    upload = client.post("/api/participant/registration-draft/documentation",
                         files={"documentation": (filename, content, "application/octet-stream")})
    assert upload.status_code == 200, upload.text
    doc = upload.json()["file"]
    payload["project"]["documentation"] = [doc]
    reg = client.post("/api/participant/registration", json=payload)
    assert reg.status_code == 201, reg.text
    bucket.download.assert_called_once_with(doc["fileId"])
    assert store["project_documents"][0]["document_type"] == "report"
    dashboard = client.get("/api/participant/dashboard").json()
    assert dashboard["project"]["documentation"][0]["fileId"] == doc["fileId"]
    with patch("app.services.supabase_client.get_supabase_client", return_value=_MemSB(store)):
        response = client.get(doc["url"])
        assert response.status_code == 200, response.text
        assert response.content == content
        assert response.headers["content-disposition"].startswith("attachment")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert client.get(doc["url"] + ".other").status_code in {403, 404}


@pytest.mark.parametrize("size,expected", [(0, 422), (15*1024*1024, 201), (15*1024*1024+1, 422)])
def test_top_level_document_size(hosted_files, size, expected):
    client, _, payload, _, storage = hosted_files
    storage.from_.return_value.info.return_value = {"size": size}
    assert client.post("/api/participant/registration", json=payload).status_code == expected


@pytest.mark.parametrize("name", ["Team Orion", "TEAM ORION", "  team  Orion ", "Team\tORION"])
def test_team_name_unique_across_leaders(copy_env, name):
    client, store = copy_env
    store["teams"].append({"id": str(uuid.uuid4()), "team_name": "Team Orion"})
    check = client.get("/api/participant/team-name-availability", params={"name": name})
    assert check.status_code == 200 and check.json()["available"] is False
    payload = _reg_payload()
    payload["team"]["teamName"] = name
    result = client.post("/api/participant/registration", json=payload)
    assert result.status_code == 409
    assert "already taken" in result.json()["detail"]
    assert len(store["teams"]) == 1 and not store["projects"]


def test_new_team_name_and_racing_insert(copy_env, monkeypatch):
    from app.services.team_names import named_team
    from app.repositories.teammate_schema import TeamsRepository

    client, store = copy_env
    payload = _reg_payload()
    payload["team"]["teamName"] = "  Team   Orion "
    assert client.get("/api/participant/team-name-availability",
                      params={"name": "Team Orion"}).json()["available"]
    assert named_team("team orion")["id"] != named_team("Team Orion 2")["id"]

    def race(self, record):
        assert record["id"] == named_team("team orion")["id"]
        assert record["team_name"] == "Team Orion"
        raise RuntimeError('23505 duplicate key value violates unique constraint "teams_pkey"')

    monkeypatch.setattr(TeamsRepository, "create", race)
    result = client.post("/api/participant/registration", json=payload)
    assert result.status_code == 409 and "already taken" in result.json()["detail"]
    assert not store["teams"] and not store["projects"]
