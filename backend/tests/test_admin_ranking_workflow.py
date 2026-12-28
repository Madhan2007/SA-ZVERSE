from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.auth import get_current_user
from app.core.config import Settings, get_settings
from app.main import app

HACK_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
PROJ_1_ID = "11111111-bbbb-bbbb-bbbb-111111111111"
ADMIN_1_ID = "aaaaaaaa-0000-0000-0000-000000000001"
ADMIN_2_ID = "aaaaaaaa-0000-0000-0000-000000000002"
EVAL_ID = "eeeeeeee-0000-0000-0000-000000000001"
PART_ID = "pppppppp-0000-0000-0000-000000000001"


def _make_settings() -> Settings:
    return Settings(
        environment="development",
        jwt_secret_key="test-secret-key-at-least-32-chars-long!!",
        auth_mode="supabase",
        supabase_url="https://fake-project.supabase.co",
        supabase_service_role_key="fake-service-role-key-for-tests",
        supabase_publishable_key="fake-publishable-key-for-tests",
    )


class _AtomicRankingRPCError(Exception):
    def __init__(self, message: str, code: str = "23514") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class _FakeMigration025RPC:
    """Thread-safe model mirroring Migration 025 atomic PostgreSQL RPCs."""

    def __init__(self, *, missing_migration: bool = False) -> None:
        self.lock = threading.Lock()
        self.missing_migration = missing_migration
        self.rankings: list[dict] = [
            {
                "id": "r-1",
                "hackathon_id": HACK_ID,
                "project_id": PROJ_1_ID,
                "rank_position": 1,
                "final_rank": None,
                "submitted_to_admin": True,
                "admin_review_status": "pending",
                "admin_reviewed_by": None,
                "admin_review_note": None,
                "published_at": None,
                "published_by": None,
            }
        ]
        self.audit: list[dict] = []

    def client_for(self, user_id: str, role: str):
        parent = self

        class _Call:
            def __init__(self, fn_name: str, params: dict) -> None:
                self.fn_name = fn_name
                self.params = params

            def execute(self):
                if parent.missing_migration:
                    raise _AtomicRankingRPCError(
                        f"Could not find the function public.{self.fn_name} in the schema cache",
                        code="PGRST202",
                    )
                with parent.lock:
                    if self.fn_name == "generate_l1_rankings":
                        if any(
                            r["submitted_to_admin"]
                            or r["admin_review_status"] in {"approved", "published"}
                            for r in parent.rankings
                        ):
                            raise _AtomicRankingRPCError(
                                "Cannot regenerate rankings: rankings are submitted, approved, or published.",
                                code="23514",
                            )
                        return SimpleNamespace(data=None)

                    if role != "admin":
                        raise _AtomicRankingRPCError(
                            "Only administrators can perform this action.",
                            code="42501",
                        )

                    if self.fn_name == "approve_hackathon_rankings":
                        if any(r["admin_review_status"] == "published" for r in parent.rankings):
                            raise _AtomicRankingRPCError(
                                "Rankings have already been published and cannot be approved again."
                            )
                        if any(r["admin_review_status"] == "approved" for r in parent.rankings):
                            raise _AtomicRankingRPCError("Rankings have already been approved.")
                        if any(not r["submitted_to_admin"] for r in parent.rankings):
                            raise _AtomicRankingRPCError(
                                "All ranking rows must be submitted to Admin before approval."
                            )
                        note = (self.params.get("decision_note") or "").strip() or "Rankings approved by Admin"
                        for r in parent.rankings:
                            r["admin_review_status"] = "approved"
                            r["admin_reviewed_by"] = user_id
                            r["admin_review_note"] = note
                            parent.audit.append(
                                {"action": "approved", "actor_id": user_id, "reason": note, "ranking_id": r["id"]}
                            )
                        return SimpleNamespace(data={"hackathonId": HACK_ID, "status": "approved", "count": len(parent.rankings)})

                    if self.fn_name == "reject_hackathon_rankings":
                        reason = (self.params.get("rejection_reason") or "").strip()
                        if not reason:
                            raise _AtomicRankingRPCError("A rejection reason is required.")
                        if any(r["admin_review_status"] == "published" for r in parent.rankings):
                            raise _AtomicRankingRPCError(
                                "Published rankings are immutable and cannot be rejected."
                            )
                        if any(not r["submitted_to_admin"] for r in parent.rankings):
                            raise _AtomicRankingRPCError("Only submitted rankings can be rejected.")
                        for r in parent.rankings:
                            r["admin_review_status"] = "rejected"
                            r["submitted_to_admin"] = False
                            r["admin_reviewed_by"] = user_id
                            r["admin_review_note"] = reason
                            parent.audit.append(
                                {"action": "rejected", "actor_id": user_id, "reason": reason, "ranking_id": r["id"]}
                            )
                        return SimpleNamespace(data={"hackathonId": HACK_ID, "status": "rejected", "count": len(parent.rankings), "reason": reason})

                    if self.fn_name == "publish_hackathon_rankings":
                        if any(r["admin_review_status"] == "published" for r in parent.rankings):
                            raise _AtomicRankingRPCError(
                                "Rankings for this hackathon have already been published."
                            )
                        if any(
                            (not r["submitted_to_admin"]) or r["admin_review_status"] != "approved"
                            for r in parent.rankings
                        ):
                            raise _AtomicRankingRPCError(
                                "Rankings must be submitted and approved by Admin before publication."
                            )
                        note = (self.params.get("publish_note") or "").strip() or "Official rankings published by Admin"
                        for r in parent.rankings:
                            r["admin_review_status"] = "published"
                            r["published_by"] = user_id
                            parent.audit.append(
                                {"action": "published", "actor_id": user_id, "reason": note, "ranking_id": r["id"]}
                            )
                        return SimpleNamespace(data={"hackathonId": HACK_ID, "status": "published", "count": len(parent.rankings)})

                    raise AssertionError(f"Unexpected RPC {self.fn_name}")

        return SimpleNamespace(rpc=lambda name, params: _Call(name, params))


def _client_as(user_id: str, role: str) -> TestClient:
    app.dependency_overrides[get_settings] = _make_settings
    app.dependency_overrides[get_current_user] = lambda: {
        "id": user_id,
        "role": role,
        "roles": [role],
        "email": f"{role}@example.com",
    }
    return TestClient(app)


def test_non_admin_cannot_approve_reject_or_publish() -> None:
    rpc = _FakeMigration025RPC()
    headers = {"Authorization": "Bearer fake-token"}
    for uid, role in ((PART_ID, "participant"), (EVAL_ID, "evaluator")):
        client = _client_as(uid, role)
        try:
            with (
                patch("app.routers.admin.get_supabase_client", return_value=SimpleNamespace()),
                patch(
                    "app.routers.admin.get_user_scoped_supabase_client",
                    return_value=rpc.client_for(uid, role),
                ),
            ):
                assert client.post("/api/admin/rankings/approve", json={"hackathonId": HACK_ID}, headers=headers).status_code == 403
                assert client.post("/api/admin/rankings/reject", json={"hackathonId": HACK_ID, "reason": "bad"}, headers=headers).status_code == 403
                assert client.post("/api/admin/rankings/publish", json={"hackathonId": HACK_ID}, headers=headers).status_code == 403
        finally:
            app.dependency_overrides.clear()


def test_reject_requires_reason_and_resets_submission() -> None:
    rpc = _FakeMigration025RPC()
    client = _client_as(ADMIN_1_ID, "admin")
    headers = {"Authorization": "Bearer fake-admin-jwt"}
    try:
        with (
            patch("app.routers.admin.get_supabase_client", return_value=SimpleNamespace()),
            patch(
                "app.routers.admin.get_user_scoped_supabase_client",
                return_value=rpc.client_for(ADMIN_1_ID, "admin"),
            ),
        ):
            missing = client.post(
                "/api/admin/rankings/reject",
                json={"hackathonId": HACK_ID, "reason": "   "},
                headers=headers,
            )
            assert missing.status_code == 422

            rejected = client.post(
                "/api/admin/rankings/reject",
                json={"hackathonId": HACK_ID, "reason": "Recheck tie-break for team 2"},
                headers=headers,
            )
            assert rejected.status_code == 200
            assert rejected.json()["status"] == "rejected"
            assert rpc.rankings[0]["submitted_to_admin"] is False
            assert rpc.audit[-1]["action"] == "rejected"
            assert rpc.audit[-1]["actor_id"] == ADMIN_1_ID
            assert "Recheck tie-break" in rpc.audit[-1]["reason"]

            # Rejected rankings cannot be published.
            pub = client.post(
                "/api/admin/rankings/publish",
                json={"hackathonId": HACK_ID},
                headers=headers,
            )
            assert pub.status_code == 409
    finally:
        app.dependency_overrides.clear()


def test_approve_publish_audit_and_immutability_and_regen_lock() -> None:
    rpc = _FakeMigration025RPC()
    client = _client_as(ADMIN_1_ID, "admin")
    headers = {"Authorization": "Bearer fake-admin-jwt"}
    try:
        with (
            patch("app.routers.admin.get_supabase_client", return_value=SimpleNamespace()),
            patch(
                "app.routers.admin.get_user_scoped_supabase_client",
                return_value=rpc.client_for(ADMIN_1_ID, "admin"),
            ),
        ):
            # Cannot publish before approval.
            assert client.post("/api/admin/rankings/publish", json={"hackathonId": HACK_ID}, headers=headers).status_code == 409

            # Approve succeeds once; duplicate returns 409.
            ok_approve = client.post(
                "/api/admin/rankings/approve",
                json={"hackathonId": HACK_ID, "note": "Verified L1 totals"},
                headers=headers,
            )
            assert ok_approve.status_code == 200
            assert ok_approve.json()["status"] == "approved"
            assert client.post("/api/admin/rankings/approve", json={"hackathonId": HACK_ID}, headers=headers).status_code == 409

            # Regeneration blocked after approval.
            regen_approved = client.post(
                f"/api/admin/supabase/rankings/generate?hackathonId={HACK_ID}",
                headers=headers,
            )
            assert regen_approved.status_code == 409

            # Publish succeeds once; published rows are immutable.
            ok_publish = client.post(
                "/api/admin/rankings/publish",
                json={"hackathonId": HACK_ID, "note": "Official release"},
                headers=headers,
            )
            assert ok_publish.status_code == 200
            assert ok_publish.json()["status"] == "published"

            assert client.post("/api/admin/rankings/publish", json={"hackathonId": HACK_ID}, headers=headers).status_code == 409
            assert client.post("/api/admin/rankings/approve", json={"hackathonId": HACK_ID}, headers=headers).status_code == 409
            assert client.post("/api/admin/rankings/reject", json={"hackathonId": HACK_ID, "reason": "Too late"}, headers=headers).status_code == 409
            assert client.post(f"/api/admin/supabase/rankings/generate?hackathonId={HACK_ID}", headers=headers).status_code == 409

            assert [a["action"] for a in rpc.audit] == ["approved", "published"]
            assert all(a["actor_id"] == ADMIN_1_ID for a in rpc.audit)
    finally:
        app.dependency_overrides.clear()


def test_concurrent_admin_decisions_produce_single_winner() -> None:
    rpc = _FakeMigration025RPC()
    headers = {"Authorization": "Bearer fake-admin-jwt"}
    app.dependency_overrides[get_settings] = _make_settings
    app.dependency_overrides[get_current_user] = lambda: {
        "id": ADMIN_1_ID,
        "role": "admin",
        "roles": ["admin"],
        "email": "admin@example.com",
    }
    client = TestClient(app)
    try:
        clients = iter([rpc.client_for(ADMIN_1_ID, "admin"), rpc.client_for(ADMIN_2_ID, "admin")])

        def _next_client(_token: str):
            return next(clients)

        def _approve(_uid: str) -> int:
            return client.post(
                "/api/admin/rankings/approve",
                json={"hackathonId": HACK_ID},
                headers=headers,
            ).status_code

        with (
            patch("app.routers.admin.get_supabase_client", return_value=SimpleNamespace()),
            patch(
                "app.routers.admin.get_user_scoped_supabase_client",
                side_effect=_next_client,
            ),
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(_approve, [ADMIN_1_ID, ADMIN_2_ID]))

        assert sorted(statuses) == [200, 409]
        assert len(rpc.audit) == 1
        assert rpc.audit[0]["action"] == "approved"
    finally:
        app.dependency_overrides.clear()


def test_unapplied_migration_025_returns_503_cleanly() -> None:
    rpc = _FakeMigration025RPC(missing_migration=True)
    client = _client_as(ADMIN_1_ID, "admin")
    headers = {"Authorization": "Bearer fake-admin-jwt"}
    try:
        with (
            patch("app.routers.admin.get_supabase_client", return_value=SimpleNamespace()),
            patch(
                "app.routers.admin.get_user_scoped_supabase_client",
                return_value=rpc.client_for(ADMIN_1_ID, "admin"),
            ),
        ):
            res = client.post(
                "/api/admin/rankings/approve",
                json={"hackathonId": HACK_ID},
                headers=headers,
            )
            assert res.status_code == 503
            assert "025_admin_ranking_decisions.sql" in res.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_adjust_and_submit_block_approved_and_published_with_409() -> None:
    from pathlib import Path
    from unittest.mock import MagicMock

    import pytest
    from fastapi import HTTPException

    from app.services.teammate_adapters import EvaluatorSupabaseAdapter

    for locked_status in ("approved", "published"):
        adapter = EvaluatorSupabaseAdapter(MagicMock())
        existing_row = {
            "id": "r-1",
            "project_id": PROJ_1_ID,
            "rank_position": 1,
            "final_rank": None,
            "submitted_to_admin": False,
            "admin_review_status": locked_status,
        }
        fake_ctx = {
            "stage": {"level2Unlocked": True, "rankingSubmissionStatus": "NOT_SUBMITTED"},
            "rankings_by_project": {PROJ_1_ID: existing_row},
            "scoped_rankings": [existing_row],
            "finalized_pids": {PROJ_1_ID},
        }
        with (
            patch.object(adapter, "_require_team_assignment", return_value=({"id": PROJ_1_ID}, {})),
            patch.object(adapter, "_build_scoped_context", return_value=fake_ctx),
        ):
            with pytest.raises(HTTPException) as exc_adj:
                adapter.adjust_ranking(
                    {"id": EVAL_ID, "role": "evaluator", "roles": ["evaluator"]},
                    "team-1",
                    updated_rank=1,
                    reason="Valid adjustment reason over 10 chars",
                )
            assert exc_adj.value.status_code == 409
            assert locked_status in exc_adj.value.detail

            with pytest.raises(HTTPException) as exc_sub:
                adapter.submit_rankings_to_admin(
                    {"id": EVAL_ID, "role": "evaluator", "roles": ["evaluator"]},
                )
            assert exc_sub.value.status_code == 409
            assert locked_status in exc_sub.value.detail

    # Static hardening check on Migration 025 SQL file (no SQL executed).
    sql_path = Path(__file__).resolve().parent.parent / "migrations" / "025_admin_ranking_decisions.sql"
    sql = sql_path.read_text(encoding="utf-8")
    assert "REVOKE ALL ON TABLE public.rankings FROM PUBLIC, anon, authenticated;" in sql
    assert "REVOKE ALL ON TABLE public.ranking_audit_history FROM PUBLIC, anon, authenticated;" in sql
    assert "rankings_protect_approved_published_delete" in sql
    assert "BEFORE DELETE ON public.rankings" in sql
    non_comment_sql = "\n".join(
        line for line in sql.splitlines() if not line.lstrip().startswith("--")
    )
    assert non_comment_sql.count("SET search_path = ''") == 6
    assert "BEGIN;" in sql and "COMMIT;" in sql
