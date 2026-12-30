from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import create_access_token, hash_password
from app.core.config import Settings, get_settings
from app.main import app


@pytest.fixture(autouse=True, scope="module")
def _force_legacy_auth_mode():
    """
    `tests/test_api.py` tests the legacy FastAPI HS256 JWT workflow
    (`AUTH_MODE=legacy`). Pin it explicitly so running the full suite works
    even when the local `.env` is configured for `AUTH_MODE=supabase`.
    """
    mp = pytest.MonkeyPatch()
    mp.setenv("AUTH_MODE", "legacy")
    get_settings.cache_clear()
    yield
    mp.undo()
    get_settings.cache_clear()
from app.services.drive_service import (
    build_drive_preview_url,
    classify_folder_files,
    extract_google_drive_file_id,
    extract_google_drive_folder_id,
)
from app.services.evaluation_logic import RUBRIC_DEFINITION, validate_and_sum_scores


def test_extract_google_drive_file_id_valid_formats() -> None:
    fid = "1AbCDefGhIjKlMnOpQrStUvWxYz"
    assert (
        extract_google_drive_file_id(f"https://drive.google.com/file/d/{fid}/view?usp=sharing")
        == fid
    )
    assert extract_google_drive_file_id(f"https://drive.google.com/file/d/{fid}/preview") == fid
    assert extract_google_drive_file_id(f"https://drive.google.com/open?id={fid}") == fid
    assert build_drive_preview_url(fid) == f"https://drive.google.com/file/d/{fid}/preview"


def test_extract_google_drive_file_id_rejects_invalid_urls() -> None:
    with pytest.raises(ValueError):
        extract_google_drive_file_id("https://youtube.com/watch?v=dQw4w9WgXcQ")
    with pytest.raises(ValueError):
        extract_google_drive_file_id("http://drive.google.com/file/d/short/view")
    with pytest.raises(ValueError):
        extract_google_drive_file_id("https://drive.google.com/drive/folders/1AbCDefGhIjKlMnOpQr")


def test_rubric_totals_100_and_validates_bounds() -> None:
    assert sum(c["maxMarks"] for c in RUBRIC_DEFINITION["criteria"]) == 100
    full_scores = {c["id"]: c["maxMarks"] for c in RUBRIC_DEFINITION["criteria"]}
    cleaned, total = validate_and_sum_scores(full_scores, require_all=True)
    assert total == 100.0
    assert len(cleaned) == 8


class _FakeQuery:
    def __init__(self, store: dict[str, list[dict]], table_name: str) -> None:
        self.store = store
        self.table_name = table_name
        self._filters: list[tuple[str, str, object]] = []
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
        self._filters.append(("eq", col, val))
        return self

    def ilike(self, col: str, val: str):
        self._filters.append(("ilike", col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        self._start = start
        self._limit = end - start + 1
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            cur = row.get(col)
            if op == "eq" and str(cur) != str(val):
                return False
            if op == "ilike" and str(cur or "").lower() != str(val).lower():
                return False
        return True

    def execute(self):
        rows = self.store.setdefault(self.table_name, [])
        if self._op == "select":
            matched = [r for r in rows if self._matches(r)]
            if self._limit is not None:
                start = getattr(self, "_start", 0)
                matched = matched[start:start + self._limit]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for idx, item in enumerate(items):
                row = {"id": item.get("id") or str(uuid.uuid4()), **item}
                rows.append(row)
                inserted.append(row)
            return SimpleNamespace(data=inserted)
        if self._op == "update":
            updated = []
            for row in rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(row)
            return SimpleNamespace(data=updated)
        if self._op == "delete":
            kept = []
            deleted = []
            for row in rows:
                if self._matches(row):
                    deleted.append(row)
                else:
                    kept.append(row)
            self.store[self.table_name] = kept
            if self.table_name == "teams" and deleted:
                deleted_ids = {str(r.get("id")) for r in deleted}
                for child_table in ("team_members", "projects", "evaluations", "rankings"):
                    if child_table in self.store:
                        self.store[child_table] = [
                            r
                            for r in self.store[child_table]
                            if str(r.get("team_id")) not in deleted_ids
                        ]
            return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


class _FakeSupabase:
    def __init__(self, store: dict[str, list[dict]]) -> None:
        self.store = store

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.store, name)


def _make_store() -> dict[str, list[dict]]:
    return {
        "users": [
            {
                "id": "11111111-1111-1111-1111-111111111111",
                "email": "participant@sazverse.dev",
                "username": "participant1",
                "full_name": "Demo Participant",
                "password_hash": hash_password("Participant@123"),
                "role": "participant",
                "accepted_terms": False,
            },
            {
                "id": "22222222-2222-2222-2222-222222222222",
                "email": "evaluator@sazverse.dev",
                "username": "evaluator1",
                "full_name": "Dr. Ananya Rao",
                "password_hash": hash_password("Evaluator@123"),
                "role": "evaluator",
                "accepted_terms": True,
            },
            {
                "id": "33333333-3333-3333-3333-333333333333",
                "email": "admin@sazverse.dev",
                "username": "admin1",
                "full_name": "Admin User",
                "password_hash": hash_password("Admin@123"),
                "role": "admin",
                "accepted_terms": True,
            },
        ],
        "domains": [
            {
                "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                "name": "Healthcare AI",
                "description": "Clinical triage & medical agents",
            }
        ],
        "teams": [],
        "team_members": [],
        "projects": [],
        "evaluations": [],
        "rankings": [],
    }


def _sample_registration_payload(drive_url: str) -> dict:
    return {
        "team": {
            "teamName": "Synapse Collective",
            "teamSize": 2,
            "collegeName": "IIT Roorkee",
            "department": "CSE",
            "leaderName": "Ishita Sharma",
            "leaderEmail": "participant@sazverse.dev",
            "leaderPhone": "+919876543210",
            "members": [
                {
                    "name": "Kabir Malhotra",
                    "email": "kabir@example.com",
                    "phone": "+919876543211",
                }
            ],
        },
        "project": {
            "projectTitle": "MedTriage Copilot",
            "domain": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "problemStatement": "Clinical triage delays",
            "objectives": "Automate structured intake",
            "technologies": "FastAPI, LangGraph, Supabase",
            "githubUrl": "https://github.com/example/medtriage",
            "demoVideoUrl": drive_url,
        },
    }


def _patch_supabase(fake_sb: _FakeSupabase):
    return (
        patch("app.core.auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.participant.get_supabase_client", return_value=fake_sb),
        patch("app.routers.evaluator.get_supabase_client", return_value=fake_sb),
        patch("app.routers.admin.get_supabase_client", return_value=fake_sb),
    )


def test_jwt_secret_validation_rejects_weak_secrets_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret_key="")
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            jwt_secret_key="dev-insecure-secret-change-in-production-32chars",
        )
    with pytest.raises(ValidationError):
        Settings(environment="production", jwt_secret_key="too-short-secret")

    dev_settings = Settings(environment="development", jwt_secret_key="")
    assert len(dev_settings.jwt_secret_key) >= 32
    assert dev_settings.jwt_secret_key != "dev-insecure-secret-change-in-production-32chars"


def test_end_to_end_registration_drive_validation_and_playback() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        assert client.get("/health").status_code == 200

        participant_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])
        admin_token = create_access_token(store["users"][2])

        drive_id = "1AbCDefGhIjKlMnOpQrStUvWxYz"
        drive_url = f"https://drive.google.com/file/d/{drive_id}/view?usp=sharing"
        reg_payload = _sample_registration_payload(drive_url)

        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {participant_token}"},
            data={"registration": json.dumps(reg_payload)},
        )
        assert reg_resp.status_code == 201
        reg_data = reg_resp.json()
        assert reg_data["drive_file_id"] == drive_id
        assert reg_data["demo_video_url"] == drive_url

        # Legitimate evaluator playback returns validated embeddable preview URL
        file_resp = client.get(
            f"/api/evaluator/files/{drive_id}",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert file_resp.status_code == 200
        assert file_resp.json()["preview_url"] == f"https://drive.google.com/file/d/{drive_id}/preview"

        # Authenticated admin dashboard includes normalized demoVideo
        admin_resp = client.get(
            "/api/admin/dashboard",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert admin_resp.status_code == 200
        teams = admin_resp.json()["teams"]
        assert len(teams) == 1
        assert teams[0]["project"]["demoVideo"]["driveFileId"] == drive_id


def test_unauthenticated_access_rejected() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)
    drive_url = "https://drive.google.com/file/d/1AbCDefGhIjKlMnOpQrStUvWxYz/view"

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        assert (
            client.post(
                "/api/participant/registration",
                data={"registration": json.dumps(_sample_registration_payload(drive_url))},
            ).status_code
            == 401
        )
        assert client.get("/api/participant/dashboard").status_code == 401
        assert client.get("/api/admin/dashboard").status_code == 401
        assert (
            client.post(
                "/api/admin/evaluations/teams-1/correction-approval",
                json={"approved": True},
            ).status_code
            == 401
        )
        assert client.get("/api/evaluator/teams").status_code == 401
        assert (
            client.get("/api/evaluator/files/1AbCDefGhIjKlMnOpQrStUvWxYz").status_code
            == 401
        )


def test_rbac_and_participant_data_isolation() -> None:
    store = _make_store()
    store["users"].append(
        {
            "id": "44444444-4444-4444-4444-444444444444",
            "email": "other.participant@sazverse.dev",
            "username": "participant2",
            "full_name": "Other Participant",
            "password_hash": hash_password("Participant@123"),
            "role": "participant",
            "accepted_terms": True,
        }
    )
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)
    drive_url = "https://drive.google.com/file/d/1AbCDefGhIjKlMnOpQrStUvWxYz/view"

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        p1_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])
        p2_token = create_access_token(store["users"][3])

        # Incorrect roles receive 403
        assert (
            client.get(
                "/api/admin/dashboard",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/admin/dashboard",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/evaluator/teams",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/evaluator/files/1AbCDefGhIjKlMnOpQrStUvWxYz",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/participant/dashboard",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).status_code
            == 403
        )

        # Participant 2 submits registration claiming Participant 1's email;
        # leader_id must bind strictly to Participant 2, not Participant 1.
        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {p2_token}"},
            data={"registration": json.dumps(_sample_registration_payload(drive_url))},
        )
        assert reg_resp.status_code == 201
        team_id = reg_resp.json()["teamId"]
        assert store["teams"][0]["leader_id"] == "44444444-4444-4444-4444-444444444444"

        # Participant 1 cannot view Participant 2's team dashboard
        assert (
            client.get(
                f"/api/participant/dashboard?team_id={team_id}",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 403
        )


def test_finalized_evaluation_lock_and_admin_correction_approval() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)
    drive_url = "https://drive.google.com/file/d/1AbCDefGhIjKlMnOpQrStUvWxYz/view"

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        participant_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])
        admin_token = create_access_token(store["users"][2])

        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {participant_token}"},
            data={"registration": json.dumps(_sample_registration_payload(drive_url))},
        )
        team_id = reg_resp.json()["teamId"]

        full_scores = {c["id"]: c["maxMarks"] for c in RUBRIC_DEFINITION["criteria"]}
        # Finalize evaluation
        fin_resp = client.post(
            f"/api/evaluator/teams/{team_id}/evaluation/finalize",
            headers={"Authorization": f"Bearer {eval_token}"},
            json={"scores": full_scores, "comments": "Initial finalized review"},
        )
        assert fin_resp.status_code == 200
        assert fin_resp.json()["status"] == "FINALIZED"

        # Direct draft/finalize edit attempts on finalized evaluation must fail
        tampered_scores = {**full_scores, "presentation": 1}
        assert (
            client.put(
                f"/api/evaluator/teams/{team_id}/evaluation/draft",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": tampered_scores, "comments": "Tamper"},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/evaluator/teams/{team_id}/evaluation/finalize",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": tampered_scores, "comments": "Tamper"},
            ).status_code
            == 409
        )
        assert store["evaluations"][0]["total_score"] == 100.0

        # Request correction — must NOT unlock evaluation automatically
        corr_resp = client.post(
            f"/api/evaluator/teams/{team_id}/evaluation/correction-request",
            headers={"Authorization": f"Bearer {eval_token}"},
            json={"reason": "Need to adjust presentation score due to verified typo."},
        )
        assert corr_resp.status_code == 200
        assert corr_resp.json()["status"] == "PENDING_ADMIN_AUTHORIZATION"
        assert (
            client.put(
                f"/api/evaluator/teams/{team_id}/evaluation/draft",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": tampered_scores, "comments": "Bypass"},
            ).status_code
            == 409
        )

        # Evaluator cannot self-approve correction request
        assert (
            client.post(
                f"/api/admin/evaluations/{team_id}/correction-approval",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"approved": True},
            ).status_code
            == 403
        )

        # Admin rejects -> returns to FINALIZED and remains locked
        reject_resp = client.post(
            f"/api/admin/evaluations/{team_id}/correction-approval",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"approved": False, "note": "Insufficient evidence"},
        )
        assert reject_resp.status_code == 200
        assert reject_resp.json()["status"] == "FINALIZED"
        assert (
            client.put(
                f"/api/evaluator/teams/{team_id}/evaluation/draft",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": tampered_scores, "comments": "Still locked"},
            ).status_code
            == 409
        )

        # Request again and Admin approves -> reopened as DRAFT, preserving evaluator_id & scores
        assert (
            client.post(
                f"/api/evaluator/teams/{team_id}/evaluation/correction-request",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"reason": "Confirmed scoring entry discrepancy on presentation."},
            ).status_code
            == 200
        )
        approve_resp = client.post(
            f"/api/admin/evaluations/{team_id}/correction-approval",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"approved": True, "note": "Approved for single correction"},
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["status"] == "DRAFT"
        assert approve_resp.json()["evaluatorId"] == "22222222-2222-2222-2222-222222222222"
        assert store["evaluations"][0]["total_score"] == 100.0

        # Now evaluator can update and re-finalize
        re_fin = client.post(
            f"/api/evaluator/teams/{team_id}/evaluation/finalize",
            headers={"Authorization": f"Bearer {eval_token}"},
            json={"scores": tampered_scores, "comments": "Corrected presentation mark"},
        )
        assert re_fin.status_code == 200
        assert re_fin.json()["totalScore"] == 96.0
        assert re_fin.json()["evaluatorId"] == "22222222-2222-2222-2222-222222222222"


def test_arbitrary_drive_file_id_rejected() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        patch("app.routers.evaluator.drive_playback_service.stream_or_preview") as mock_drive,
    ):
        eval_token = create_access_token(store["users"][1])
        admin_token = create_access_token(store["users"][2])

        # Unregistered Google Drive file ID must be rejected with 404 without calling Drive API
        resp_eval = client.get(
            "/api/evaluator/files/9UnregisteredDriveFileId123",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert resp_eval.status_code == 404

        resp_admin = client.get(
            "/api/evaluator/files/9UnregisteredDriveFileId123",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert resp_admin.status_code == 404

        # Unregistered local file ID also rejected
        resp_local = client.get(
            "/api/evaluator/files/local-00000000000000000000000000000000",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert resp_local.status_code == 404

        mock_drive.assert_not_called()


def test_extract_google_drive_folder_id_validation() -> None:
    folder_id = "1FolderAbCDefGhIjKlMnOpQrSt"
    assert (
        extract_google_drive_folder_id(
            f"https://drive.google.com/drive/folders/{folder_id}?usp=sharing"
        )
        == folder_id
    )
    assert (
        extract_google_drive_folder_id(
            f"https://drive.google.com/drive/u/0/folders/{folder_id}"
        )
        == folder_id
    )
    assert (
        extract_google_drive_folder_id(f"https://drive.google.com/folderview?id={folder_id}")
        == folder_id
    )

    with pytest.raises(ValueError):
        extract_google_drive_folder_id(
            f"https://drive.google.com/file/d/{folder_id}/view"
        )
    with pytest.raises(ValueError):
        extract_google_drive_folder_id("https://example.com/drive/folders/123456789012")
    with pytest.raises(ValueError):
        extract_google_drive_folder_id("http://drive.google.com/drive/folders/123456789012")


def test_google_drive_folder_submission_workflow() -> None:
    store = _make_store()
    store["users"].append(
        {
            "id": "44444444-4444-4444-4444-444444444444",
            "email": "other.participant@sazverse.dev",
            "username": "participant2",
            "full_name": "Other Participant",
            "password_hash": hash_password("Participant@123"),
            "role": "participant",
            "accepted_terms": True,
        }
    )
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    folder_id = "1FolderAbCDefGhIjKlMnOpQrSt"
    folder_url = f"https://drive.google.com/drive/folders/{folder_id}?usp=sharing"
    complete_files = [
        {"id": "1VidFileId123456", "name": "demo.mp4", "mimeType": "video/mp4", "size": "102400"},
        {"id": "1DocFileId123456", "name": "project_report.pdf", "mimeType": "application/pdf", "size": "51200"},
        {
            "id": "1PptFileId123456",
            "name": "pitch_deck.pptx",
            "mimeType": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "size": "40960",
        },
        {"id": "1ArchFileId12345", "name": "architecture.png", "mimeType": "image/png", "size": "20480"},
        {"id": "1SuppFileId12345", "name": "dataset_sample.csv", "mimeType": "text/csv", "size": "4096"},
    ]
    incomplete_files = [
        {"id": "1VidFileId123456", "name": "demo.mp4", "mimeType": "video/mp4", "size": "102400"},
        {"id": "1DocFileId123456", "name": "project_report.pdf", "mimeType": "application/pdf", "size": "51200"},
    ]

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        p1_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])
        p2_token = create_access_token(store["users"][3])

        # Register Team 1 (no demo video URL yet)
        reg_payload = _sample_registration_payload("")
        reg_payload["project"].pop("demoVideoUrl", None)
        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {p1_token}"},
            data={"registration": json.dumps(reg_payload)},
        )
        assert reg_resp.status_code == 201
        team1_id = reg_resp.json()["teamId"]

        # 1. Unauthorized / wrong-role attempts
        assert (
            client.post(
                "/api/participant/drive-folder",
                json={"folder_url": folder_url},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"folder_url": folder_url},
            ).status_code
            == 403
        )

        # 2. Participant 2 cannot submit or modify Team 1's folder
        assert (
            client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p2_token}"},
                json={"folder_url": folder_url, "team_id": team1_id},
            ).status_code
            == 403
        )

        # 3. Invalid folder URL rejected with 422
        assert (
            client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"folder_url": "https://drive.google.com/file/d/1VidFileId123456/view"},
            ).status_code
            == 422
        )

        # 3b. Without Google Service Account or OAuth configured, backend refuses to assume folder is accessible
        with (
            patch(
                "app.routers.participant.drive_playback_service.has_service_account",
                return_value=False,
            ),
            patch(
                "app.routers.participant.drive_playback_service.has_oauth_credentials",
                return_value=False,
            ),
        ):
            unconfigured_resp = client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"folder_url": folder_url, "team_id": team1_id},
            )
        assert unconfigured_resp.status_code == 503

        # 4. Inaccessible folder rejected cleanly (never assumes valid URL == accessible)
        async def _inaccessible_folder(_fid: str):
            raise HTTPException(
                status_code=422,
                detail="Google Drive folder is not accessible to the evaluation service.",
            )

        with patch(
            "app.routers.participant.drive_playback_service.verify_and_list_folder",
            side_effect=_inaccessible_folder,
        ):
            inacc_resp = client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"folder_url": folder_url, "team_id": team1_id},
            )
            assert inacc_resp.status_code == 422
            assert "not accessible" in inacc_resp.json()["detail"].lower()

        # 5. Missing required files rejected with structured missing_files & checklist
        async def _missing_files_folder(fid: str):
            return {
                "folder_id": fid,
                "folder_name": "TeamAlpha_Sruthi_CSE-AIML",
                "folder_url": f"https://drive.google.com/drive/folders/{fid}",
                **classify_folder_files(incomplete_files),
            }

        with patch(
            "app.routers.participant.drive_playback_service.verify_and_list_folder",
            side_effect=_missing_files_folder,
        ):
            miss_resp = client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"folder_url": folder_url, "team_id": team1_id},
            )
            assert miss_resp.status_code == 422
            miss_body = miss_resp.json()
            assert "PPT / Presentation" in miss_body["missing_files"]
            assert "Architecture Diagram" in miss_body["missing_files"]

        # 6. Valid accessible folder with all required files succeeds and persists
        async def _complete_folder(fid: str):
            return {
                "folder_id": fid,
                "folder_name": "TeamAlpha_Sruthi_CSE-AIML",
                "folder_url": f"https://drive.google.com/drive/folders/{fid}",
                **classify_folder_files(complete_files),
            }

        with patch(
            "app.routers.participant.drive_playback_service.verify_and_list_folder",
            side_effect=_complete_folder,
        ):
            ok_resp = client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"folder_url": folder_url, "team_id": team1_id},
            )
            assert ok_resp.status_code == 200
            ok_body = ok_resp.json()
            assert ok_body["status"] == "verified"
            assert ok_body["folderId"] == folder_id
            assert ok_body["checklist"]["demoVideo"] is True
            assert ok_body["checklist"]["documentation"] is True
            assert ok_body["checklist"]["presentation"] is True
            assert ok_body["checklist"]["architectureDiagram"] is True
            assert ok_body["checklist"]["supportingFilesCount"] == 1

        # Dashboard returns saved folder URL & metadata
        dash_resp = client.get(
            "/api/participant/dashboard",
            headers={"Authorization": f"Bearer {p1_token}"},
        )
        assert dash_resp.status_code == 200
        assert (
            dash_resp.json()["project"]["driveFolderUrl"]
            == f"https://drive.google.com/drive/folders/{folder_id}"
        )

        # 7. Evaluator can preview every registered project file (video, doc, ppt, arch),
        # while arbitrary IDs and mismatched team_id scopes are rejected.
        for expected_fid in (
            "1VidFileId123456",
            "1DocFileId123456",
            "1PptFileId123456",
            "1ArchFileId12345",
        ):
            preview_resp = client.get(
                f"/api/evaluator/files/{expected_fid}?team_id={team1_id}",
                headers={"Authorization": f"Bearer {eval_token}"},
            )
            assert preview_resp.status_code == 200
            assert (
                preview_resp.json()["preview_url"]
                == f"https://drive.google.com/file/d/{expected_fid}/preview"
            )

        assert (
            client.get(
                f"/api/evaluator/files/1VidFileId123456?team_id=other-team-id",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).status_code
            == 404
        )
        assert (
            client.get(
                "/api/evaluator/files/1ArbitraryDriveFile999",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).status_code
            == 404
        )


def test_evaluation_detail_and_ranking_history_contracts() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        participant_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])

        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {participant_token}"},
            data={
                "registration": json.dumps(
                    _sample_registration_payload(
                        "https://drive.google.com/file/d/1EvalDetailVideo001/view"
                    )
                )
            },
        )
        assert reg_resp.status_code == 201
        team_id = reg_resp.json()["teamId"]

        scores = {
            "problem_relevance": 9,
            "agent_architecture": 14,
            "tool_integration": 14,
            "testing_reliability": 9,
            "innovation": 14,
            "reasoning_decision": 14,
            "working_prototype": 14,
            "presentation": 5,
        }
        assert (
            client.post(
                f"/api/evaluator/teams/{team_id}/evaluation/finalize",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": scores, "comments": "Strong multi-agent pipeline."},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/evaluator/rankings/{team_id}/adjust",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"updatedRank": 1, "reason": "Confirmed manual tie-break review."},
            ).status_code
            == 200
        )

        # Unauthenticated & participant roles rejected
        assert client.get(f"/api/evaluator/teams/{team_id}/evaluation-detail").status_code == 401
        assert (
            client.get(
                f"/api/evaluator/teams/{team_id}/evaluation-detail",
                headers={"Authorization": f"Bearer {participant_token}"},
            ).status_code
            == 403
        )
        assert client.get("/api/evaluator/ranking-history").status_code == 401
        assert (
            client.get(
                "/api/evaluator/ranking-history",
                headers={"Authorization": f"Bearer {participant_token}"},
            ).status_code
            == 403
        )

        # Full EvaluationHistory detail contract matches frontend modal expectations
        detail_resp = client.get(
            f"/api/evaluator/teams/{team_id}/evaluation-detail",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        for required_key in (
            "team",
            "evaluation",
            "rubric",
            "ranking",
            "rankingAudit",
            "submission",
        ):
            assert required_key in detail
        assert detail["team"]["id"] == team_id
        assert detail["team"]["project"]["title"] == "MedTriage Copilot"
        assert detail["evaluation"]["status"] == "FINALIZED"
        assert detail["ranking"]["finalRank"] == 1
        assert len(detail["rankingAudit"]) >= 1
        assert detail["rankingAudit"][0]["action"] == "MANUAL_RANK_ADJUSTMENT"

        # Ranking history endpoint returns chronological audit entries
        hist_resp = client.get(
            f"/api/evaluator/ranking-history?teamId={team_id}",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert hist_resp.status_code == 200
        hist = hist_resp.json()
        assert isinstance(hist, list)
        assert hist[0]["teamId"] == team_id


def test_evaluator_teams_pagination_beyond_100_teams() -> None:
    store = _make_store()
    domain_id = store["domains"][0]["id"]
    for idx in range(125):
        tid = f"team-page-{idx:03d}"
        store["teams"].append(
            {
                "id": tid,
                "team_name": f"Paged Team {idx:03d}",
                "leader_id": store["users"][0]["id"],
                "domain_id": domain_id,
                "stage_status": "pending",
                "created_at": f"2026-01-01T00:00:{idx % 60:02d}+00:00",
            }
        )
        store["projects"].append(
            {
                "id": f"proj-page-{idx:03d}",
                "team_id": tid,
                "project_title": f"Agent Project {idx:03d}",
                "problem_statement": "Problem",
                "objectives": "Objectives",
                "technologies": "FastAPI",
                "github_url": "https://github.com/example/repo",
                "demo_video_url": f"https://drive.google.com/file/d/1PagedVid{idx:05d}X/view",
                "drive_file_id": f"1PagedVid{idx:05d}X",
            }
        )

    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        eval_token = create_access_token(store["users"][1])
        page1 = client.get(
            "/api/evaluator/teams?page=1&pageSize=100",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert page1.status_code == 200
        d1 = page1.json()
        assert d1["total"] == 125
        assert len(d1["items"]) == 100

        page2 = client.get(
            "/api/evaluator/teams?page=2&pageSize=100",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert page2.status_code == 200
        d2 = page2.json()
        assert d2["total"] == 125
        assert len(d2["items"]) == 25

        all_ids = {t["id"] for t in d1["items"]} | {t["id"] for t in d2["items"]}
        assert len(all_ids) == 125


def test_participant_files_isolation_and_dashboard_routes() -> None:
    store = _make_store()
    other_participant = {
        "id": "44444444-4444-4444-4444-444444444444",
        "email": "participant2@sazverse.dev",
        "username": "participant2",
        "full_name": "Other Leader",
        "password_hash": hash_password("Participant@123"),
        "role": "participant",
        "accepted_terms": True,
    }
    store["users"].append(other_participant)
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        p1_token = create_access_token(store["users"][0])
        p2_token = create_access_token(other_participant)
        eval_token = create_access_token(store["users"][1])

        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {p1_token}"},
            data={
                "registration": json.dumps(
                    _sample_registration_payload(
                        "https://drive.google.com/file/d/1OwnTeamDriveVid1/view"
                    )
                )
            },
        )
        assert reg_resp.status_code == 201
        team1_id = reg_resp.json()["teamId"]

        # Dashboard emits participant-scoped file routes, never evaluator-only endpoints
        dash_resp = client.get(
            "/api/participant/dashboard",
            headers={"Authorization": f"Bearer {p1_token}"},
        )
        assert dash_resp.status_code == 200
        demo_meta = dash_resp.json()["project"]["demoVideo"]
        assert demo_meta["authorizedEndpoint"] == "/api/participant/files/1OwnTeamDriveVid1"
        assert "/api/evaluator/" not in json.dumps(dash_resp.json())

        # Unauthenticated rejected
        assert client.get("/api/participant/files/1OwnTeamDriveVid1").status_code == 401
        # Evaluator role rejected on participant file route
        assert (
            client.get(
                "/api/participant/files/1OwnTeamDriveVid1",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).status_code
            == 403
        )
        # Arbitrary unregistered ID rejected with 404
        assert (
            client.get(
                "/api/participant/files/1ArbitraryDriveId99",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 404
        )
        # Other participant blocked with 403
        assert (
            client.get(
                f"/api/participant/files/1OwnTeamDriveVid1?team_id={team1_id}",
                headers={"Authorization": f"Bearer {p2_token}"},
            ).status_code
            == 403
        )
        # Owning participant receives authorized preview metadata (mode=preview)
        own_resp = client.get(
            "/api/participant/files/1OwnTeamDriveVid1?mode=preview",
            headers={"Authorization": f"Bearer {p1_token}"},
        )
        assert own_resp.status_code == 200
        assert (
            own_resp.json()["preview_url"]
            == "https://drive.google.com/file/d/1OwnTeamDriveVid1/preview"
        )
        # Evaluator preview mode also succeeds for registered project file
        eval_prev = client.get(
            "/api/evaluator/files/1OwnTeamDriveVid1?mode=preview",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert eval_prev.status_code == 200
        assert (
            eval_prev.json()["preview_url"]
            == "https://drive.google.com/file/d/1OwnTeamDriveVid1/preview"
        )


def test_login_exposes_accepted_terms() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        r_false = client.post(
            "/api/auth/login",
            json={
                "username": "participant1",
                "password": "Participant@123",
                "role": "participant",
            },
        )
        assert r_false.status_code == 200
        assert r_false.json()["user"]["accepted_terms"] is False

        r_true = client.post(
            "/api/auth/login",
            json={
                "username": "evaluator1",
                "password": "Evaluator@123",
                "role": "evaluator",
            },
        )
        assert r_true.status_code == 200
        assert r_true.json()["user"]["accepted_terms"] is True


def test_demo_video_url_submission_workflow_and_locks() -> None:
    store = _make_store()
    store["users"].append(
        {
            "id": "44444444-4444-4444-4444-444444444444",
            "email": "participant2@sazverse.dev",
            "username": "participant2",
            "full_name": "Other Participant",
            "password_hash": hash_password("Participant@123"),
            "role": "participant",
            "accepted_terms": True,
        }
    )
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    first_id = "1DemoVideoFirstId001"
    first_url = f"https://drive.google.com/file/d/{first_id}/view?usp=sharing"
    second_id = "1DemoVideoSecondId02"
    second_url = f"https://drive.google.com/open?id={second_id}"
    third_id = "1DemoVideoThirdId003"
    third_url = f"https://drive.google.com/file/d/{third_id}/view"

    from app.services.drive_service import GoogleDrivePlaybackService

    unconfigured_drive_svc = GoogleDrivePlaybackService(
        settings=Settings(
            environment="development",
            jwt_secret_key="",
            google_oauth_client_id="",
            google_oauth_client_secret="",
            google_oauth_refresh_token="",
            google_drive_organizer_folder_id="",
        )
    )

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        patch("app.routers.participant.drive_playback_service", unconfigured_drive_svc),
    ):
        p1_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])
        admin_token = create_access_token(store["users"][2])
        p2_token = create_access_token(store["users"][3])

        # Register Team 1 without a demo video URL initially
        reg_payload = _sample_registration_payload("")
        reg_payload["project"].pop("demoVideoUrl", None)
        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {p1_token}"},
            data={"registration": json.dumps(reg_payload)},
        )
        assert reg_resp.status_code == 201
        team1_id = reg_resp.json()["teamId"]

        # Dashboard initially shows Not Submitted and unlocked
        init_dash = client.get(
            "/api/participant/dashboard",
            headers={"Authorization": f"Bearer {p1_token}"},
        )
        assert init_dash.status_code == 200
        assert init_dash.json()["demoVideoSubmissionStatus"] == "pending"
        assert init_dash.json()["demoVideoLocked"] is False

        # Auth & RBAC enforcement
        assert (
            client.post(
                "/api/participant/demo-video",
                json={"demo_video_url": first_url},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"demo_video_url": first_url, "team_id": team1_id},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {p2_token}"},
                json={"demo_video_url": first_url, "team_id": team1_id},
            ).status_code
            == 403
        )

        # Invalid URLs rejected with 422
        for bad_url in (
            "",
            "https://drive.google.com/drive/folders/1FolderAbCDefGhIjKlMnOpQrSt",
            "http://drive.google.com/file/d/1DemoVideoFirstId001/view",
            "https://example.com/file/d/1DemoVideoFirstId001/view",
            "https://user:pass@drive.google.com/file/d/1DemoVideoFirstId001/view",
            "https://drive.google.com/file/d/short/view",
            "https://drive.google.com/file/d/1DemoVideoFirstId001/view\nfoo",
        ):
            bad_resp = client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"demo_video_url": bad_url, "team_id": team1_id},
            )
            assert bad_resp.status_code == 422, f"Expected 422 for {bad_url!r}"

        # Valid submission succeeds WITHOUT Google Service Account / billing upgrade
        # and does NOT falsely claim accessVerified=True
        submit_resp = client.post(
            "/api/participant/demo-video",
            headers={"Authorization": f"Bearer {p1_token}"},
            json={"demoVideoUrl": first_url, "teamId": team1_id},
        )
        assert submit_resp.status_code == 200
        s_body = submit_resp.json()
        assert s_body["teamId"] == team1_id
        assert s_body["demoVideoUrl"] == first_url
        assert s_body["driveFileId"] == first_id
        assert s_body["status"] == "submitted"
        assert s_body["accessVerified"] is False
        assert s_body["evaluationLocked"] is False

        # Participant can update link while unlocked (and during draft evaluation)
        scores = {
            "problem_relevance": 9,
            "agent_architecture": 14,
            "tool_integration": 14,
            "testing_reliability": 9,
            "innovation": 14,
            "reasoning_decision": 14,
            "working_prototype": 14,
            "presentation": 5,
        }
        assert (
            client.put(
                f"/api/evaluator/teams/{team1_id}/evaluation/draft",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": scores, "comments": "Draft in progress"},
            ).status_code
            == 200
        )

        update_resp = client.post(
            "/api/participant/demo-video",
            headers={"Authorization": f"Bearer {p1_token}"},
            json={"demo_video_url": second_url, "team_id": team1_id},
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["demoVideoUrl"] == second_url
        assert update_resp.json()["driveFileId"] == second_id
        # Draft evaluation scores remain untouched
        assert store["evaluations"][0]["comments"] == "Draft in progress"

        # Finalize evaluation -> participant demo video URL updates AND folder route are locked (409)
        assert (
            client.post(
                f"/api/evaluator/teams/{team1_id}/evaluation/finalize",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"scores": scores, "comments": "Finalized"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"demo_video_url": third_url, "team_id": team1_id},
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/participant/drive-folder",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={
                    "folder_url": "https://drive.google.com/drive/folders/1FolderAbCDefGhIjKlMnOpQrSt",
                    "team_id": team1_id,
                },
            ).status_code
            == 409
        )
        locked_dash = client.get(
            "/api/participant/dashboard",
            headers={"Authorization": f"Bearer {p1_token}"},
        )
        assert locked_dash.status_code == 200
        assert locked_dash.json()["demoVideoLocked"] is True
        assert locked_dash.json()["demoVideoSubmissionStatus"] == "submitted"

        # Correction request keeps participant locked (409)
        assert (
            client.post(
                f"/api/evaluator/teams/{team1_id}/evaluation/correction-request",
                headers={"Authorization": f"Bearer {eval_token}"},
                json={"reason": "Verify demo link playback details."},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"demo_video_url": third_url, "team_id": team1_id},
            ).status_code
            == 409
        )
        corr_dash = client.get(
            "/api/participant/dashboard",
            headers={"Authorization": f"Bearer {p1_token}"},
        )
        assert corr_dash.status_code == 200
        assert corr_dash.json()["demoVideoLocked"] is True

        # Admin approves reopen -> draft -> participant can update again
        assert (
            client.post(
                f"/api/admin/evaluations/{team1_id}/correction-approval",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"approved": True, "note": "Reopened for link update"},
            ).status_code
            == 200
        )
        reopen_resp = client.post(
            "/api/participant/demo-video",
            headers={"Authorization": f"Bearer {p1_token}"},
            json={"demo_video_url": third_url, "team_id": team1_id},
        )
        assert reopen_resp.status_code == 200
        assert reopen_resp.json()["demoVideoUrl"] == third_url

        # Admin dashboard exposes link, status, and honest accessVerified flag; blocks non-admins
        assert client.get("/api/admin/dashboard").status_code == 401
        assert (
            client.get(
                "/api/admin/dashboard",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 403
        )
        admin_dash = client.get(
            "/api/admin/dashboard",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert admin_dash.status_code == 200
        admin_proj = admin_dash.json()["teams"][0]["project"]
        assert admin_proj["demoVideoUrl"] == third_url
        assert admin_proj["demoVideoStatus"] == "Submitted"
        assert admin_proj["demoVideoAccessVerified"] is False

        # Evaluator project endpoint exposes updated link; blocks participants & unauthenticated
        assert client.get(f"/api/evaluator/teams/{team1_id}/project").status_code == 401
        assert (
            client.get(
                f"/api/evaluator/teams/{team1_id}/project",
                headers={"Authorization": f"Bearer {p1_token}"},
            ).status_code
            == 403
        )
        eval_proj = client.get(
            f"/api/evaluator/teams/{team1_id}/project",
            headers={"Authorization": f"Bearer {eval_token}"},
        )
        assert eval_proj.status_code == 200
        eval_data = eval_proj.json()["project"]
        assert eval_data["demoVideoUrl"] == third_url
        assert eval_data["driveFileId"] == third_id
        assert eval_data["demoVideo"]["accessVerified"] is False


def test_organizer_oauth_copy_workflow_and_error_handling() -> None:
    from app.services.drive_service import GoogleDrivePlaybackService

    store = _make_store()
    fake_sb = _FakeSupabase(store)
    client = TestClient(app)

    organizer_folder_id = "1w3r-ZfdTZQf0ISTb5YLsL2a3Q5ytxETT"
    src_id_1 = "1SourceVideoOne00001"
    src_url_1 = f"https://drive.google.com/file/d/{src_id_1}/view?usp=sharing"
    copy_id_1 = "1CopiedVideoOne00001"
    src_id_2 = "1SourceVideoTwo00002"
    src_url_2 = f"https://drive.google.com/file/d/{src_id_2}/view?usp=sharing"
    copy_id_2 = "1CopiedVideoTwo00002"

    oauth_settings = Settings(
        DRIVE_COPY_ENABLED=True,
        environment="development",
        jwt_secret_key="",
        google_oauth_client_id="client-id.apps.googleusercontent.com",
        google_oauth_client_secret="client-secret-placeholder",
        google_oauth_refresh_token="refresh-token-placeholder",
        google_drive_organizer_folder_id=organizer_folder_id,
        google_drive_organizer_email="organizer@example.com",
    )
    oauth_service = GoogleDrivePlaybackService(settings=oauth_settings)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        p1_token = create_access_token(store["users"][0])
        eval_token = create_access_token(store["users"][1])
        admin_token = create_access_token(store["users"][2])

        reg_payload = _sample_registration_payload("")
        reg_payload["project"].pop("demoVideoUrl", None)
        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {p1_token}"},
            data={"registration": json.dumps(reg_payload)},
        )
        assert reg_resp.status_code == 201
        team_id = reg_resp.json()["teamId"]

        # 1. Mock OAuth token refresh + metadata GET + files.copy POST + cleanup PATCH
        class _FakeResp:
            def __init__(self, status_code: int, payload: dict) -> None:
                self.status_code = status_code
                self._payload = payload

            def json(self) -> dict:
                return self._payload

        recorded_calls: list[tuple[str, str, dict | None]] = []
        active_copy_id = copy_id_1
        copy_override: list[_FakeResp] = []
        meta_override: list[_FakeResp] = []
        token_override: list[_FakeResp] = []

        class _FakeAsyncClient:
            def __init__(self, **_kwargs) -> None:
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args) -> None:
                return None

            async def post(self, url: str, data=None, json=None, **_kwargs):
                recorded_calls.append(("POST", url, json or data))
                if "oauth2.googleapis.com/token" in url:
                    if token_override:
                        return token_override.pop(0)
                    return _FakeResp(200, {"access_token": "fake-access-token", "expires_in": 3600})
                if url.endswith("/copy"):
                    if copy_override:
                        return copy_override.pop(0)
                    return _FakeResp(
                        200,
                        {
                            "id": active_copy_id,
                            "name": (json or {}).get("name", "copied.mp4"),
                            "mimeType": "video/mp4",
                            "size": "123456",
                            "parents": [organizer_folder_id],
                            "webViewLink": f"https://drive.google.com/file/d/{active_copy_id}/view",
                        },
                    )
                raise AssertionError(f"Unexpected POST {url}")

            async def get(self, url: str, **_kwargs):
                recorded_calls.append(("GET", url, None))
                if meta_override:
                    return meta_override.pop(0)
                return _FakeResp(
                    200,
                    {
                        "id": "src",
                        "name": "demo.mp4",
                        "mimeType": "video/mp4",
                        "size": "123456",
                        "trashed": False,
                        "capabilities": {"canCopy": True},
                    },
                )

            async def patch(self, url: str, json=None, **_kwargs):
                recorded_calls.append(("PATCH", url, json))
                return _FakeResp(200, {"id": "trashed", "trashed": True})

        with (
            patch("app.routers.participant.drive_playback_service", oauth_service),
            patch("app.services.drive_service.httpx.AsyncClient", _FakeAsyncClient),
        ):
            # Initial copy succeeds into organizer folder 1w3r-ZfdTZQf0ISTb5YLsL2a3Q5ytxETT
            resp1 = client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"demo_video_url": src_url_1, "team_id": team_id},
            )
            assert resp1.status_code == 200
            b1 = resp1.json()
            assert b1["status"] == "copied"
            assert b1["copyStatus"] == "copied"
            assert b1["copiedToOrganizer"] is True
            assert b1["accessVerified"] is True
            assert b1["copiedFileId"] == copy_id_1
            assert b1["driveFileId"] == copy_id_1
            assert b1["organizerFolderId"] == organizer_folder_id
            assert b1["sourceVideoUrl"] == src_url_1
            assert any(
                m == "POST"
                and f"/files/{src_id_1}/copy" in u
                and (payload or {}).get("parents") == [organizer_folder_id]
                for m, u, payload in recorded_calls
            )

            # Internal copy record is hidden from supportingFiles attachment list
            dash_resp = client.get(
                "/api/participant/dashboard",
                headers={"Authorization": f"Bearer {p1_token}"},
            )
            assert dash_resp.status_code == 200
            assert dash_resp.json()["demoVideoSubmissionStatus"] == "copied"
            assert dash_resp.json()["demoVideoCopiedToOrganizer"] is True
            assert dash_resp.json()["demoVideoAccessVerified"] is True
            assert dash_resp.json()["project"]["supportingFiles"] == []

            # Admin & Evaluator see Copied status & organizer copy URL
            admin_proj = client.get(
                "/api/admin/dashboard",
                headers={"Authorization": f"Bearer {admin_token}"},
            ).json()["teams"][0]["project"]
            assert admin_proj["demoVideoStatus"] == "Copied"
            assert admin_proj["demoVideoAccessVerified"] is True
            assert admin_proj["copiedVideoUrl"] == f"https://drive.google.com/file/d/{copy_id_1}/view"

            eval_proj = client.get(
                f"/api/evaluator/teams/{team_id}/project",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).json()["project"]
            assert eval_proj["demoVideoStatus"] == "Copied"
            assert eval_proj["demoVideoAccessVerified"] is True
            assert eval_proj["demoVideo"]["copiedFileId"] == copy_id_1

            # Re-submission copies new video and trashes ONLY the previous organizer copy
            active_copy_id = copy_id_2
            recorded_calls.clear()
            resp2 = client.post(
                "/api/participant/demo-video",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"demo_video_url": src_url_2, "team_id": team_id},
            )
            assert resp2.status_code == 200
            assert resp2.json()["copiedFileId"] == copy_id_2
            patched = [u for m, u, payload in recorded_calls if m == "PATCH" and payload == {"trashed": True}]
            assert len(patched) == 1
            assert copy_id_1 in patched[0]
            assert src_id_1 not in patched[0]

            # Inaccessible file -> 422
            meta_override.append(_FakeResp(404, {"error": {"message": "Not found"}}))
            assert (
                client.post(
                    "/api/participant/demo-video",
                    headers={"Authorization": f"Bearer {p1_token}"},
                    json={"demo_video_url": src_url_1, "team_id": team_id},
                ).status_code
                == 422
            )

            # Non-video file -> 422
            meta_override.append(
                _FakeResp(
                    200,
                    {
                        "id": src_id_1,
                        "name": "report.pdf",
                        "mimeType": "application/pdf",
                        "trashed": False,
                        "capabilities": {"canCopy": True},
                    },
                )
            )
            assert (
                client.post(
                    "/api/participant/demo-video",
                    headers={"Authorization": f"Bearer {p1_token}"},
                    json={"demo_video_url": src_url_1, "team_id": team_id},
                ).status_code
                == 422
            )

            # Copy disabled by owner (copyRequiresWriterPermission) -> 422
            meta_override.append(
                _FakeResp(
                    200,
                    {
                        "id": src_id_1,
                        "name": "demo.mp4",
                        "mimeType": "video/mp4",
                        "trashed": False,
                        "capabilities": {"canCopy": False},
                    },
                )
            )
            assert (
                client.post(
                    "/api/participant/demo-video",
                    headers={"Authorization": f"Bearer {p1_token}"},
                    json={"demo_video_url": src_url_1, "team_id": team_id},
                ).status_code
                == 422
            )

            # Storage quota exceeded -> 507
            copy_override.append(
                _FakeResp(
                    403,
                    {"error": {"errors": [{"reason": "storageQuotaExceeded"}]}},
                )
            )
            assert (
                client.post(
                    "/api/participant/demo-video",
                    headers={"Authorization": f"Bearer {p1_token}"},
                    json={"demo_video_url": src_url_1, "team_id": team_id},
                ).status_code
                == 507
            )

            # Expired/revoked OAuth refresh token -> 503 with actionable message
            fresh_oauth = GoogleDrivePlaybackService(settings=oauth_settings)
            token_override.append(_FakeResp(400, {"error": "invalid_grant"}))
            with patch("app.routers.participant.drive_playback_service", fresh_oauth):
                tok_resp = client.post(
                    "/api/participant/demo-video",
                    headers={"Authorization": f"Bearer {p1_token}"},
                    json={"demo_video_url": src_url_1, "team_id": team_id},
                )
                assert tok_resp.status_code == 503
                assert "event administrator" in tok_resp.json()["detail"].lower()
                assert "7 days" not in tok_resp.json()["detail"].lower()


def test_drive_network_errors_and_oauth_playback_wording() -> None:
    import asyncio
    import httpx
    from app.services.drive_service import GoogleDrivePlaybackService

    oauth_settings = Settings(
        environment="development",
        jwt_secret_key="",
        google_oauth_client_id="dummy-client-id",
        google_oauth_client_secret="super-secret-value-never-leak",
        google_oauth_refresh_token="super-refresh-token-never-leak",
        google_drive_organizer_folder_id="1w3r-ZfdTZQf0ISTb5YLsL2a3Q5ytxETT",
    )

    class _TokenTimeoutClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args) -> None:
            return None

        async def post(self, *_args, **_kwargs):
            raise httpx.ReadTimeout("timed out with super-secret-value-never-leak")

    class _TokenConnectErrClient(_TokenTimeoutClient):
        async def post(self, *_args, **_kwargs):
            raise httpx.ConnectError("network down with super-refresh-token-never-leak")

    svc1 = GoogleDrivePlaybackService(settings=oauth_settings)
    with patch("app.services.drive_service.httpx.AsyncClient", _TokenTimeoutClient):
        with pytest.raises(HTTPException) as exc1:
            asyncio.run(svc1._get_oauth_access_token())
        assert exc1.value.status_code == 504
        assert "super-secret-value-never-leak" not in str(exc1.value.detail)

    svc2 = GoogleDrivePlaybackService(settings=oauth_settings)
    with patch("app.services.drive_service.httpx.AsyncClient", _TokenConnectErrClient):
        with pytest.raises(HTTPException) as exc2:
            asyncio.run(svc2._get_oauth_access_token())
        assert exc2.value.status_code == 502
        assert "super-refresh-token-never-leak" not in str(exc2.value.detail)

    class _CopyFailClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args) -> None:
            return None

        async def get(self, *_args, **_kwargs):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "id": "1SourceVideoNetErr01",
                    "name": "demo.mp4",
                    "mimeType": "video/mp4",
                    "size": "102400",
                    "trashed": False,
                    "capabilities": {"canCopy": True},
                },
            )

        async def post(self, url: str, **_kwargs):
            if "oauth2.googleapis.com/token" in url:
                return SimpleNamespace(
                    status_code=200,
                    json=lambda: {"access_token": "tok-abc", "expires_in": 3600},
                )
            raise httpx.ConnectError("copy link failed")

    svc3 = GoogleDrivePlaybackService(settings=oauth_settings)
    with patch("app.services.drive_service.httpx.AsyncClient", _CopyFailClient):
        with pytest.raises(HTTPException) as exc3:
            asyncio.run(svc3.copy_file_to_organizer_folder("1SourceVideoNetErr01"))
        assert exc3.value.status_code == 502

    class _Stream403Client:
        def __init__(self, **_kwargs) -> None:
            pass

        def build_request(self, *_args, **_kwargs):
            return object()

        async def send(self, *_args, **_kwargs):
            async def _aclose():
                return None

            return SimpleNamespace(status_code=403, aclose=_aclose)

        async def aclose(self) -> None:
            return None

    svc4 = GoogleDrivePlaybackService(settings=oauth_settings)
    svc4._cached_oauth_token = "tok-cached"
    svc4._oauth_token_expires_at = 9_999_999_999.0
    with patch("app.services.drive_service.httpx.AsyncClient", _Stream403Client):
        resp = asyncio.run(svc4.stream_or_preview("1SourceVideoNetErr01"))
        body = json.loads(resp.body.decode("utf-8"))
        assert "configured Google account" in body["note"]
        assert "Service Account" not in body["note"]

        with pytest.raises(HTTPException) as exc4:
            asyncio.run(svc4.stream_or_preview("1SourceVideoNetErr01", mode="stream"))
        assert exc4.value.status_code == 403
        assert "configured Google account" in str(exc4.value.detail)
        assert "Service Account" not in str(exc4.value.detail)


def test_registration_cleans_up_orphan_team_on_project_failure() -> None:
    store = _make_store()
    fake_sb = _FakeSupabase(store)
    orig_table = fake_sb.table

    class _FailingProjectQuery(_FakeQuery):
        def execute(self):
            if self._op == "insert":
                return SimpleNamespace(data=[])
            return super().execute()

    def _patched_table(name: str):
        if name == "projects":
            return _FailingProjectQuery(store, name)
        return orig_table(name)

    fake_sb.table = _patched_table
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        participant_token = create_access_token(store["users"][0])
        resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {participant_token}"},
            data={
                "registration": json.dumps(
                    _sample_registration_payload(
                        "https://drive.google.com/file/d/1OrphanRollbackTest01/view"
                    )
                )
            },
        )
        assert resp.status_code == 500
        assert store["teams"] == []
        assert store["team_members"] == []


def test_supabase_missing_or_placeholder_credentials_return_503_with_cors() -> None:
    client = TestClient(app)
    expected_msg = "The service is temporarily unavailable. Please try again later."

    for url, key in (
        ("", ""),
        ("https://your-project-ref.supabase.co", "your-supabase-service-role-key"),
        ("not-a-valid-url", "sb_secret_real_looking_key"),
        ("https://valid.supabase.co", "your-service-role-key"),
    ):
        fake_settings = Settings(
            environment="development",
            jwt_secret_key="",
            auth_mode="legacy",
            supabase_url=url,
            supabase_service_role_key=key,
        )
        with (
            patch("app.services.supabase_client.get_settings", return_value=fake_settings),
            patch("app.core.config.get_settings", return_value=fake_settings),
        ):
            resp = client.post(
                "/api/auth/login",
                headers={"Origin": "http://localhost:5173"},
                json={
                    "username": "participant1",
                    "password": "Participant@123",
                    "role": "participant",
                },
            )
            assert resp.status_code == 503
            assert resp.json()["detail"] == expected_msg
            assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
            if url:
                assert url not in resp.text
            if key:
                assert key not in resp.text
