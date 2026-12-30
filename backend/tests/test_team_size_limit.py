"""
Automated tests for the strict SA-ZVERSE-AI team-size rule:
- Maximum 2 participants per team, INCLUDING the team leader.
- Allowed: 1 leader (solo), or 1 leader + 1 member (2 participants total).
- Forbidden: > 2 participants per team.

Includes multi-threaded concurrency tests proving simultaneous registrations,
member additions, and invitation acceptances cannot exceed 2 participants.
No live Supabase connection or SQL execution occurs.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import create_access_token, hash_password
from app.core.authorization import (
    assert_can_accept_team_invitation,
    assert_can_add_team_member,
)
from app.core.config import Settings, get_settings
from app.main import app


@pytest.fixture(autouse=True, scope="module")
def _force_legacy_auth_mode():
    """
    `tests/test_team_size_limit.py` exercises team-size limits under the legacy
    FastAPI HS256 JWT workflow (`AUTH_MODE=legacy`). Individual Supabase-mode
    checks override `get_settings` explicitly.
    """
    mp = pytest.MonkeyPatch()
    mp.setenv("AUTH_MODE", "legacy")
    get_settings.cache_clear()
    yield
    mp.undo()
    get_settings.cache_clear()
from app.models.participant import TeamInput
from app.repositories.teammate_schema import TeammateDatabase
from app.services.team_membership import TeamSizeLimitError


class _ThreadSafeQuery:
    def __init__(
        self,
        store: dict[str, list[dict]],
        lock: threading.Lock,
        table_name: str,
        *,
        insert_delay_s: float = 0.0,
    ) -> None:
        self.store = store
        self.lock = lock
        self.table_name = table_name
        self.insert_delay_s = insert_delay_s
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
        if self._op == "insert" and self.insert_delay_s > 0:
            time.sleep(self.insert_delay_s)

        with self.lock:
            rows = self.store.setdefault(self.table_name, [])
            if self._op == "select":
                matched = [dict(r) for r in rows if self._matches(r)]
                if self._limit is not None:
                    start = getattr(self, "_start", 0)
                    matched = matched[start:start + self._limit]
                return SimpleNamespace(data=matched)
            if self._op == "insert":
                items = self._payload if isinstance(self._payload, list) else [self._payload]
                inserted = []
                for item in items:
                    row = {"id": item.get("id") or str(uuid.uuid4()), **item}
                    rows.append(row)
                    inserted.append(dict(row))
                return SimpleNamespace(data=inserted)
            if self._op == "update":
                updated = []
                for row in rows:
                    if self._matches(row):
                        row.update(self._payload)
                        updated.append(dict(row))
                return SimpleNamespace(data=updated)
            if self._op == "delete":
                kept = []
                deleted = []
                for row in rows:
                    if self._matches(row):
                        deleted.append(dict(row))
                    else:
                        kept.append(row)
                self.store[self.table_name] = kept
                if self.table_name == "teams" and deleted:
                    deleted_ids = {str(r.get("id")) for r in deleted}
                    for child in ("team_members", "projects", "evaluations", "rankings"):
                        if child in self.store:
                            self.store[child] = [
                                r
                                for r in self.store[child]
                                if str(r.get("team_id")) not in deleted_ids
                            ]
                return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


class _ThreadSafeSupabase:
    def __init__(self, store: dict[str, list[dict]], *, insert_delay_s: float = 0.0) -> None:
        self.store = store
        self._lock = threading.Lock()
        self.insert_delay_s = insert_delay_s

    def table(self, name: str) -> _ThreadSafeQuery:
        return _ThreadSafeQuery(
            self.store, self._lock, name, insert_delay_s=self.insert_delay_s
        )


def _make_store() -> dict[str, list[dict]]:
    return {
        "users": [
            {
                "id": "11111111-1111-1111-1111-111111111111",
                "email": "leader@sazverse.dev",
                "username": "leader1",
                "full_name": "Team Leader",
                "password_hash": hash_password("Leader@123"),
                "role": "participant",
                "accepted_terms": True,
            },
            {
                "id": "22222222-2222-2222-2222-222222222222",
                "email": "member2@sazverse.dev",
                "username": "member2",
                "full_name": "Second Member",
                "password_hash": hash_password("Member@123"),
                "role": "participant",
                "accepted_terms": True,
            },
            {
                "id": "33333333-3333-3333-3333-333333333333",
                "email": "member3@sazverse.dev",
                "username": "member3",
                "full_name": "Third Candidate",
                "password_hash": hash_password("Member@123"),
                "role": "participant",
                "accepted_terms": True,
            },
            {
                "id": "44444444-4444-4444-4444-444444444444",
                "email": "evaluator@sazverse.dev",
                "username": "eval1",
                "full_name": "Evaluator One",
                "password_hash": hash_password("Eval@123"),
                "role": "evaluator",
                "accepted_terms": True,
            },
            {
                "id": "55555555-5555-5555-5555-555555555555",
                "email": "admin@sazverse.dev",
                "username": "admin1",
                "full_name": "Admin One",
                "password_hash": hash_password("Admin@123"),
                "role": "admin",
                "accepted_terms": True,
            },
        ],
        "domains": [
            {
                "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                "name": "Healthcare AI",
                "description": "Medical agents",
            }
        ],
        "teams": [],
        "team_members": [],
        "team_invitations": [],
        "projects": [],
        "evaluations": [],
        "rankings": [],
    }


def _patch_supabase(fake_sb: _ThreadSafeSupabase):
    return (
        patch("app.core.auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.auth.get_supabase_client", return_value=fake_sb),
        patch("app.routers.participant.get_supabase_client", return_value=fake_sb),
        patch("app.routers.evaluator.get_supabase_client", return_value=fake_sb),
        patch("app.routers.admin.get_supabase_client", return_value=fake_sb),
    )


def _reg_payload(team_size: int, members: list[dict], leader_email: str = "leader@sazverse.dev") -> dict:
    return {
        "team": {
            "teamName": "Duo Innovators",
            "teamSize": team_size,
            "collegeName": "Test College",
            "department": "CSE",
            "leaderName": "Team Leader",
            "leaderEmail": leader_email,
            "leaderPhone": "+919876543210",
            "members": members,
        },
        "project": {
            "projectTitle": "Duo AI Agent",
            "domain": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "problemStatement": "Automating hackathon coordination",
            "objectives": "Keep teams compliant",
            "technologies": "FastAPI, React",
            "githubUrl": "https://github.com/example/duo-ai",
        },
    }


def test_team_input_model_enforces_max_two_participants() -> None:
    base = {
        "teamName": "Alpha",
        "leaderName": "Alice",
        "leaderEmail": "alice@example.com",
    }
    solo = TeamInput.model_validate({**base, "teamSize": 1, "members": []})
    assert solo.team_size == 1

    pair = TeamInput.model_validate(
        {
            **base,
            "teamSize": 2,
            "members": [{"name": "Bob", "email": "bob@example.com", "phone": "9999999999"}],
        }
    )
    assert pair.team_size == 2

    # > 2 participants rejected
    with pytest.raises(ValidationError):
        TeamInput.model_validate({**base, "teamSize": 3, "members": []})

    with pytest.raises(ValidationError):
        TeamInput.model_validate({**base, "teamSize": 0, "members": []})

    with pytest.raises(ValidationError):
        TeamInput.model_validate(
            {
                **base,
                "teamSize": 2,
                "members": [
                    {"name": "Bob", "email": "bob@example.com"},
                    {"name": "Carol", "email": "carol@example.com"},
                ],
            }
        )

    # Mismatch between teamSize and members rejected
    with pytest.raises(ValidationError):
        TeamInput.model_validate({**base, "teamSize": 2, "members": []})

    with pytest.raises(ValidationError):
        TeamInput.model_validate(
            {
                **base,
                "teamSize": 1,
                "members": [{"name": "Bob", "email": "bob@example.com"}],
            }
        )

    # Leader duplicated as member (case-insensitive) rejected
    with pytest.raises(ValidationError):
        TeamInput.model_validate(
            {
                **base,
                "teamSize": 2,
                "members": [{"name": "Alice Dup", "email": "ALICE@EXAMPLE.COM"}],
            }
        )


def test_authorization_guards_for_member_add_and_invitation_acceptance() -> None:
    participant = {"id": "p2", "email": "p2@example.com", "role": "participant"}
    evaluator = {"id": "e1", "email": "e1@example.com", "role": "evaluator"}

    assert_can_add_team_member(
        current_member_count_excluding_leader=0,
        leader_id="p1",
        leader_email="p1@example.com",
        candidate_user_id="p2",
        candidate_email="p2@example.com",
    )

    with pytest.raises(HTTPException) as full_exc:
        assert_can_add_team_member(
            current_member_count_excluding_leader=1,
            leader_id="p1",
            leader_email="p1@example.com",
            candidate_user_id="p3",
            candidate_email="p3@example.com",
        )
    assert full_exc.value.status_code == 409

    with pytest.raises(HTTPException) as leader_dup_exc:
        assert_can_add_team_member(
            current_member_count_excluding_leader=0,
            leader_id="p1",
            leader_email="p1@example.com",
            candidate_user_id="p1",
            candidate_email="P1@example.com",
        )
    assert leader_dup_exc.value.status_code == 409

    with pytest.raises(HTTPException) as unauth_exc:
        assert_can_accept_team_invitation(
            None,
            invitation_status="pending",
            current_total_members=1,
            invited_email="p2@example.com",
        )
    assert unauth_exc.value.status_code == 401

    with pytest.raises(HTTPException) as role_exc:
        assert_can_accept_team_invitation(
            evaluator,
            invitation_status="pending",
            current_total_members=1,
            invited_email="e1@example.com",
        )
    assert role_exc.value.status_code == 403

    with pytest.raises(HTTPException) as wrong_user_exc:
        assert_can_accept_team_invitation(
            participant,
            invitation_status="pending",
            current_total_members=1,
            invited_user_id="other-id",
            invited_email="other@example.com",
        )
    assert wrong_user_exc.value.status_code == 403

    with pytest.raises(HTTPException) as exp_exc:
        assert_can_accept_team_invitation(
            participant,
            invitation_status="pending",
            current_total_members=1,
            invited_email="p2@example.com",
            is_expired=True,
        )
    assert exp_exc.value.status_code == 410

    with pytest.raises(HTTPException) as used_exc:
        assert_can_accept_team_invitation(
            participant,
            invitation_status="accepted",
            current_total_members=1,
            invited_email="p2@example.com",
        )
    assert used_exc.value.status_code == 409

    with pytest.raises(HTTPException) as inv_full_exc:
        assert_can_accept_team_invitation(
            participant,
            invitation_status="pending",
            current_total_members=2,
            invited_email="p2@example.com",
        )
    assert inv_full_exc.value.status_code == 409


def test_registration_endpoint_allows_1_or_2_and_rejects_over_limit() -> None:
    store = _make_store()
    fake_sb = _ThreadSafeSupabase(store)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        leader_token = create_access_token(store["users"][0])
        second_token = create_access_token(store["users"][1])

        # Invalid: 3 declared
        r3 = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            data={"registration": json.dumps(_reg_payload(3, []))},
        )
        assert r3.status_code == 422

        # Invalid: 2 additional members (3 total)
        r_two_extra = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            data={
                "registration": json.dumps(
                    _reg_payload(
                        2,
                        [
                            {"name": "B", "email": "b@example.com", "phone": "9999999991"},
                            {"name": "C", "email": "c@example.com", "phone": "9999999992"},
                        ],
                    )
                )
            },
        )
        assert r_two_extra.status_code == 422

        # Invalid: declared 2 but 0 additional members
        r_mismatch = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            data={"registration": json.dumps(_reg_payload(2, []))},
        )
        assert r_mismatch.status_code == 422

        # Invalid: leader listed again as member
        r_dup = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            data={
                "registration": json.dumps(
                    _reg_payload(
                        2,
                        [
                            {
                                "name": "Leader Again",
                                "email": "LEADER@SAZVERSE.DEV",
                                "phone": "9999999991",
                            }
                        ],
                    )
                )
            },
        )
        assert r_dup.status_code == 422

        # Valid solo (1 leader)
        r_solo = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            data={"registration": json.dumps(_reg_payload(1, []))},
        )
        assert r_solo.status_code == 201
        assert r_solo.json()["team_size"] == 1
        assert len(store["team_members"]) == 0

        pair = _reg_payload(
            2,
            [{"name": "Partner", "email": "partner@example.com", "phone": "9999999999"}],
            leader_email="member2@sazverse.dev",
        )
        headers = {"Authorization": f"Bearer {second_token}"}
        duplicate = client.post("/api/participant/registration", headers=headers, json=pair)
        assert duplicate.status_code == 409
        assert "already taken" in duplicate.json()["detail"]

        pair["team"]["teamName"] = "Second Team"
        r_pair = client.post(
            "/api/participant/registration",
            headers=headers,
            data={"registration": json.dumps(pair)},
        )
        assert r_pair.status_code == 201
        assert r_pair.json()["team_size"] == 2
        assert len(store["team_members"]) == 1


def test_concurrent_duplicate_leader_registrations_create_only_one_team() -> None:
    store = _make_store()
    fake_sb = _ThreadSafeSupabase(store, insert_delay_s=0.05)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        leader_token = create_access_token(store["users"][0])
        barrier = threading.Barrier(2)

        def _submit():
            barrier.wait()
            return client.post(
                "/api/participant/registration",
                headers={"Authorization": f"Bearer {leader_token}"},
                json=_reg_payload(1, []),
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: _submit(), range(2)))

        assert sorted(statuses) == [201, 409]
        assert len(store["teams"]) == 1


def test_add_member_and_concurrent_adds_never_exceed_two() -> None:
    store = _make_store()
    fake_sb = _ThreadSafeSupabase(store, insert_delay_s=0.05)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        leader_token = create_access_token(store["users"][0])
        other_token = create_access_token(store["users"][1])

        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            json=_reg_payload(1, []),
        )
        assert reg_resp.status_code == 201
        team_id = reg_resp.json()["teamId"]

        # Another participant cannot add members to leader's team
        assert (
            client.post(
                f"/api/participant/teams/{team_id}/members",
                headers={"Authorization": f"Bearer {other_token}"},
                json={"name": "Intruder", "email": "intruder@example.com", "phone": "1234567890"},
            ).status_code
            == 403
        )

        # Simultaneous member additions for the same solo team -> strictly 1 succeeds
        barrier = threading.Barrier(2)
        payloads = [
            {"name": "Member A", "email": "a@example.com", "phone": "9999999991"},
            {"name": "Member B", "email": "b@example.com", "phone": "9999999992"},
        ]

        def _add(member_body: dict) -> int:
            barrier.wait()
            return client.post(
                f"/api/participant/teams/{team_id}/members",
                headers={"Authorization": f"Bearer {leader_token}"},
                json=member_body,
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_add, payloads))

        assert sorted(statuses) == [201, 409]
        team_members = [m for m in store["team_members"] if m["team_id"] == team_id]
        assert len(team_members) == 1
        assert store["teams"][0]["team_size"] == 2

        # Sequential 3rd participant attempt also rejected with 409
        assert (
            client.post(
                f"/api/participant/teams/{team_id}/members",
                headers={"Authorization": f"Bearer {leader_token}"},
                json={"name": "Member C", "email": "c@example.com", "phone": "9999999993"},
            ).status_code
            == 409
        )


def test_invitation_acceptance_join_and_concurrent_accept_race() -> None:
    store = _make_store()
    fake_sb = _ThreadSafeSupabase(store, insert_delay_s=0.05)
    client = TestClient(app)

    p1, p2, p3, p4, p5 = _patch_supabase(fake_sb)
    with p1, p2, p3, p4, p5:
        leader_token = create_access_token(store["users"][0])
        m2_token = create_access_token(store["users"][1])
        m3_token = create_access_token(store["users"][2])
        eval_token = create_access_token(store["users"][3])

        reg_resp = client.post(
            "/api/participant/registration",
            headers={"Authorization": f"Bearer {leader_token}"},
            json=_reg_payload(1, []),
        )
        assert reg_resp.status_code == 201
        team_id = reg_resp.json()["teamId"]

        future_iso = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        past_iso = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

        inv_m2 = str(uuid.uuid4())
        inv_m3 = str(uuid.uuid4())
        inv_expired = str(uuid.uuid4())
        store["team_invitations"].extend(
            [
                {
                    "id": inv_m2,
                    "team_id": team_id,
                    "invited_user_id": store["users"][1]["id"],
                    "invited_email": store["users"][1]["email"],
                    "invited_name": "Second Member",
                    "status": "pending",
                    "expires_at": future_iso,
                },
                {
                    "id": inv_m3,
                    "team_id": team_id,
                    "invited_user_id": store["users"][2]["id"],
                    "invited_email": store["users"][2]["email"],
                    "invited_name": "Third Candidate",
                    "status": "pending",
                    "expires_at": future_iso,
                },
                {
                    "id": inv_expired,
                    "team_id": team_id,
                    "invited_user_id": store["users"][2]["id"],
                    "invited_email": store["users"][2]["email"],
                    "invited_name": "Expired Invite",
                    "status": "pending",
                    "expires_at": past_iso,
                },
            ]
        )

        # Auth, RBAC, wrong invitee, wrong team_id, and expiry checks
        assert client.post(f"/api/participant/invitations/{inv_m2}/accept").status_code == 401
        assert (
            client.post(
                f"/api/participant/invitations/{inv_m2}/accept",
                headers={"Authorization": f"Bearer {eval_token}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/participant/invitations/{inv_m2}/accept",
                headers={"Authorization": f"Bearer {m3_token}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/participant/teams/{uuid.uuid4()}/join",
                headers={"Authorization": f"Bearer {m2_token}"},
                json={"invitation_id": inv_m2},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/participant/invitations/{inv_expired}/accept",
                headers={"Authorization": f"Bearer {m3_token}"},
            ).status_code
            == 410
        )

        # Supabase auth mode rejects legacy JWTs (401) and fails closed (503) for Supabase tokens
        from app.core.config import get_settings

        current_settings = get_settings()
        app.dependency_overrides[get_settings] = lambda: Settings(
            environment="development",
            jwt_secret_key=current_settings.jwt_secret_key,
            auth_mode="supabase",
            supabase_url="https://avjezfukuimxmjibcwaw.supabase.co",
        )
        try:
            # Legacy FastAPI JWT must NEVER authenticate when AUTH_MODE=supabase
            assert (
                client.post(
                    f"/api/participant/invitations/{inv_m2}/accept",
                    headers={"Authorization": f"Bearer {m2_token}"},
                ).status_code
                == 401
            )
            # Verified Supabase Auth token runs against the 26-table adapter (403 on wrong invitee / 404 if missing)
            with (
                patch(
                    "app.core.supabase_auth.verify_supabase_access_token",
                    return_value={"sub": store["users"][1]["id"], "email": store["users"][1]["email"]},
                ),
                patch(
                    "app.core.supabase_auth._fetch_profile_and_roles",
                    return_value=(
                        {"id": store["users"][1]["id"], "full_name": "Second Member", "account_status": "active"},
                        ["participant"],
                    ),
                ),
            ):
                assert (
                    client.post(
                        f"/api/participant/invitations/{inv_m2}/accept",
                        headers={"Authorization": "Bearer verified-supabase-token"},
                    ).status_code
                    == 403
                )
        finally:
            app.dependency_overrides.clear()

        # Concurrent acceptance of TWO DIFFERENT invitations for the SAME solo team
        barrier = threading.Barrier(2)

        def _accept(args: tuple[str, str, bool]) -> int:
            inv_id, token, via_join = args
            barrier.wait()
            if via_join:
                return client.post(
                    f"/api/participant/teams/{team_id}/join",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"invitation_id": inv_id},
                ).status_code
            return client.post(
                f"/api/participant/invitations/{inv_id}/accept",
                headers={"Authorization": f"Bearer {token}"},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(
                pool.map(_accept, [(inv_m2, m2_token, False), (inv_m3, m3_token, True)])
            )

        assert sorted(statuses) == [200, 409]
        team_members = [m for m in store["team_members"] if m["team_id"] == team_id]
        assert len(team_members) == 1
        assert store["teams"][0]["team_size"] == 2

        inv_statuses = sorted(
            row["status"]
            for row in store["team_invitations"]
            if row["id"] in {inv_m2, inv_m3}
        )
        assert inv_statuses == ["accepted", "pending"]

        # Re-accepting the already accepted invitation fails with 409
        winner_inv = next(
            row for row in store["team_invitations"] if row["status"] == "accepted"
        )
        winner_token = m2_token if winner_inv["id"] == inv_m2 else m3_token
        assert (
            client.post(
                f"/api/participant/invitations/{winner_inv['id']}/accept",
                headers={"Authorization": f"Bearer {winner_token}"},
            ).status_code
            == 409
        )


def test_teammate_repository_enforces_max_two_and_concurrency() -> None:
    store = {"team_members": [{"team_id": "t1", "participant_id": "p1", "member_role": "leader", "joined_at": "2026-01-01T00:00:00Z"}]}
    fake_sb = _ThreadSafeSupabase(store, insert_delay_s=0.05)
    db = TeammateDatabase(fake_sb)

    # Duplicate participant rejected
    with pytest.raises(TeamSizeLimitError):
        db.team_members.add_member(
            {"team_id": "t1", "participant_id": "p1", "member_role": "member"}
        )

    # Simultaneous inserts of p2 and p3 -> strictly 1 succeeds, final count == 2
    barrier = threading.Barrier(2)

    def _add(pid: str) -> str:
        barrier.wait()
        try:
            db.team_members.add_member(
                {"team_id": "t1", "participant_id": pid, "member_role": "member"}
            )
            return "ok"
        except TeamSizeLimitError:
            return "limit"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(_add, ["p2", "p3"]))

    assert sorted(outcomes) == ["limit", "ok"]
    assert len(store["team_members"]) == 2
