"""
Focused offline tests for participant-facing official results visibility
(`GET /api/participant/results` and `ParticipantSupabaseAdapter.get_published_results`).
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient

from app.core.auth import get_current_user
from app.core.config import Settings, get_settings
from app.main import app
from app.services.teammate_adapters import ParticipantSupabaseAdapter

FAKE_SUPABASE_URL = "https://mock-results.supabase.co"
FAKE_ISSUER = f"{FAKE_SUPABASE_URL}/auth/v1"
FAKE_SECRET = "results-visibility-test-secret-32chars-min!!"
PART_ID = "11111111-1111-1111-1111-111111111111"
EVAL_ID = "22222222-2222-2222-2222-222222222222"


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
        FAKE_SECRET,
        algorithm="HS256",
    )


def _make_adapter(rankings: list[dict]):
    db = SimpleNamespace(
        rankings=SimpleNamespace(list_all=lambda **_kw: list(rankings)),
        projects=SimpleNamespace(
            list_all=lambda **_kw: [
                {"id": "p1", "team_id": "t1", "project_title": "Alpha Bot", "domain_id": "d1"},
                {"id": "p2", "team_id": "t2", "project_title": "Beta Agent", "domain_id": "d1"},
            ]
        ),
        teams=SimpleNamespace(
            list_all=lambda **_kw: [
                {"id": "t1", "team_name": "Alpha", "college_name": "SAEC"},
                {"id": "t2", "team_name": "Beta", "college_name": "SAEC"},
            ]
        ),
        domains=SimpleNamespace(
            list_all=lambda **_kw: [{"id": "d1", "name": "Healthcare"}]
        ),
    )
    return ParticipantSupabaseAdapter(db)


def test_unpublished_approved_and_rejected_rankings_stay_hidden():
    adapter = _make_adapter(
        [
            {"project_id": "p1", "final_rank": 1, "total_score": 88.0, "admin_review_status": "approved"},
            {"project_id": "p2", "final_rank": 2, "total_score": 72.0, "admin_review_status": "rejected"},
            {"project_id": "p2", "rank_position": 2, "total_score": 65.0, "admin_review_status": "pending"},
            {"project_id": "p1", "rank_position": 1, "total_score": 90.0, "admin_review_status": "draft"},
        ]
    )

    res = adapter.get_published_results()
    assert res["published"] is False
    assert res["results"] == []
    assert res["message"] == "Results have not yet been officially announced. Please wait for the organizers."


def test_only_published_rankings_are_returned_sorted_without_private_fields():
    adapter = _make_adapter(
        [
            {
                "project_id": "p2",
                "final_rank": 2,
                "total_score": 76.5,
                "admin_review_status": "published",
                "published_at": "2026-12-27T12:00:00Z",
                "submission_note": "PRIVATE EVALUATOR NOTE",
            },
            {
                "project_id": "p1",
                "final_rank": 1,
                "total_score": 88.0,
                "admin_review_status": "published",
                "published_at": "2026-12-27T12:05:00Z",
                "submission_note": "PRIVATE NOTE",
            },
            {
                "project_id": "p1",
                "final_rank": 3,
                "total_score": 50.0,
                "admin_review_status": "approved",
            },
        ]
    )

    res = adapter.get_published_results()
    assert res["published"] is True
    assert res["message"] == "Official results published."
    assert res["publishedAt"] == "2026-12-27T12:05:00Z"
    assert [r["rank"] for r in res["results"]] == [1, 2]
    assert [r["teamName"] for r in res["results"]] == ["Alpha", "Beta"]
    assert res["results"][0]["totalScore"] == 88.0
    assert res["results"][0]["resultStatus"] == "Published"
    assert "submission_note" not in res["results"][0]
    assert "sourceVideoUrl" not in res["results"][0]
    assert "email" not in res["results"][0]


def test_results_endpoint_enforces_auth_and_roles():
    settings = Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url=FAKE_SUPABASE_URL,
        supabase_service_role_key="fake-key",
        supabase_jwt_audience="authenticated",
        supabase_jwt_secret=FAKE_SECRET,
    )

    class _RoleSB:
        def table(self, name: str):
            class _Q:
                def __init__(self):
                    self._uid = None
                def select(self, *_a, **_k): return self
                def eq(self, col, val):
                    if col == "user_id" or col == "id":
                        self._uid = val
                    return self
                def limit(self, *_a): return self
                def execute(self):
                    if name == "user_roles":
                        role = "participant" if self._uid == PART_ID else "evaluator"
                        return SimpleNamespace(data=[{"role": role}])
                    if name == "profiles":
                        return SimpleNamespace(data=[{"id": self._uid, "account_status": "active", "full_name": "Test"}])
                    return SimpleNamespace(data=[])
            return _Q()

    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    try:
        assert client.get("/api/participant/results").status_code == 401
        app.dependency_overrides[get_current_user] = lambda: {
            "id": EVAL_ID,
            "role": "evaluator",
            "roles": ["evaluator"],
            "email": "eval@example.com",
        }
        assert client.get("/api/participant/results").status_code == 403

        app.dependency_overrides[get_current_user] = lambda: {
            "id": PART_ID,
            "role": "participant",
            "roles": ["participant"],
            "email": "part@example.com",
        }
        with patch("app.routers.participant.get_supabase_client", return_value=_RoleSB()), patch.object(
            ParticipantSupabaseAdapter,
            "get_published_results",
            return_value={
                "published": False,
                "publishedAt": None,
                "message": "Results have not yet been officially announced. Please wait for the organizers.",
                "results": [],
            },
        ):
            resp = client.get("/api/participant/results")
            assert resp.status_code == 200
            assert resp.json()["published"] is False
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_settings, None)
