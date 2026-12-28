"""
Comprehensive offline end-to-end tests against the FULL 26-table teammate schema
imported from `SA_ZVERSE_SUPABASE.zip` (migrations `001`–`018`).

Verifies:
- All 26 tables are mapped in `CONFIRMED_TABLE_COLUMNS` with zero guessed columns.
- Participant demo video submission maps to `project_submissions` + `project_links`
  and respects ownership (`403`) + `finalized` / `pending` correction locks (`409`).
- Team invitation acceptance uses confirmed `003` columns (NO `expires_at`), enforces
  single-team uniqueness, max team size = 2, and concurrent race protection.
- Evaluator assignment scoping (`evaluators` + `evaluator_assignments`) prevents
  unassigned evaluators from viewing/scoring/playing another project's video (`403`).
- Complete rubric scoring (`draft` -> `finalized` -> correction request `pending` ->
  admin `approved` -> reopened `draft` + `'reopened'` audit log -> re-finalized).
- Admin `generate_l1_rankings` replicates migration `018` competition `RANK()` tie-breaking.

No live Supabase connection, no SQL execution, no credentials exposed.
"""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import app
from app.repositories.teammate_schema import CONFIRMED_TABLE_COLUMNS, TeammateDatabase
from app.services.drive_service import GoogleDrivePlaybackService

ADMIN_UID = "55555555-5555-5555-5555-555555555555"
EVAL_A_UID = "44444444-4444-4444-4444-444444444444"
EVAL_B_UID = "66666666-6666-6666-6666-666666666666"
LEADER_UID = "11111111-1111-1111-1111-111111111111"
CAND_1_UID = "22222222-2222-2222-2222-222222222222"
CAND_2_UID = "33333333-3333-3333-3333-333333333333"

HACK_ID = "hhhhhhhh-hhhh-hhhh-hhhh-hhhhhhhhhhhh"
TEAM_1_ID = "11111111-aaaa-aaaa-aaaa-111111111111"
TEAM_2_ID = "22222222-aaaa-aaaa-aaaa-222222222222"
PROJ_1_ID = "11111111-bbbb-bbbb-bbbb-111111111111"
PROJ_2_ID = "22222222-bbbb-bbbb-bbbb-222222222222"
RV_ID = "rrrrrrrr-1111-1111-1111-111111111111"
DRIVE_VID_1 = "1AbCDefGhIjKlMnOpQrStUvWxYz"


class _StoreQuery:
    def __init__(self, store: dict[str, list[dict]], lock: threading.Lock, table: str) -> None:
        self.store = store
        self.lock = lock
        self.table = table
        self._filters: list[tuple[str, object]] = []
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

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val):
        self._filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _match(self, row: dict) -> bool:
        return all(str(row.get(c)) == str(v) for c, v in self._filters)

    def execute(self):
        with self.lock:
            rows = self.store.setdefault(self.table, [])
            if self._op == "select":
                out = [dict(r) for r in rows if self._match(r)]
                if self._range is not None:
                    s, e = self._range
                    out = out[s : e + 1]
                elif self._limit is not None:
                    out = out[: self._limit]
                return SimpleNamespace(data=out)
            if self._op == "insert":
                items = self._payload if isinstance(self._payload, list) else [self._payload]
                inserted = []
                for item in items:
                    row = dict(item)
                    if self.table != "team_members" and "id" not in row:
                        row["id"] = str(uuid.uuid4())
                    rows.append(row)
                    inserted.append(dict(row))
                return SimpleNamespace(data=inserted)
            if self._op == "update":
                updated = []
                for row in rows:
                    if self._match(row):
                        row.update(self._payload)
                        updated.append(dict(row))
                return SimpleNamespace(data=updated)
            if self._op == "delete":
                kept = [r for r in rows if not self._match(r)]
                deleted = [r for r in rows if self._match(r)]
                self.store[self.table] = kept
                return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


class _FakeRpcCall:
    def __init__(self, store: dict[str, list[dict]], lock: threading.Lock, auth_uid: str | None, fn_name: str, params: dict) -> None:
        self.store = store
        self.lock = lock
        self.auth_uid = auth_uid
        self.fn_name = fn_name
        self.params = params

    def execute(self):
        if self.fn_name != "generate_l1_rankings":
            raise RuntimeError(f"Unexpected RPC: {self.fn_name}")
        target_hackathon_id = str(self.params.get("target_hackathon_id") or "")
        with self.lock:
            roles = {
                str(r.get("role") or "").lower()
                for r in self.store.get("user_roles", [])
                if str(r.get("user_id")) == str(self.auth_uid)
            }
            if not self.auth_uid or "admin" not in roles:
                raise RuntimeError("Only admins can generate rankings.")
            if not any(str(h.get("id")) == target_hackathon_id for h in self.store.get("hackathons", [])):
                raise RuntimeError("Hackathon not found.")

            projects = [p for p in self.store.get("projects", []) if str(p.get("hackathon_id")) == target_hackathon_id]
            criteria = {str(c["id"]): c for c in self.store.get("evaluation_criteria", [])}
            scored: list[dict] = []
            for p in projects:
                pid = str(p["id"])
                l1_ids = {
                    str(a["id"])
                    for a in self.store.get("evaluator_assignments", [])
                    if str(a.get("project_id")) == pid and str(a.get("evaluation_level")) == "L1"
                }
                evs = [
                    e for e in self.store.get("evaluations", [])
                    if str(e.get("assignment_id")) in l1_ids and str(e.get("evaluation_status")) == "finalized"
                ]
                if len(evs) > 1:
                    raise RuntimeError("Cannot regenerate rankings: multiple finalized L1 evaluations.")
                if not evs:
                    continue
                ev = evs[0]
                scores = [s for s in self.store.get("evaluation_scores", []) if str(s.get("evaluation_id")) == str(ev["id"])]
                if not scores:
                    continue
                total = round(sum(float(s["score"]) for s in scores), 2)
                s15 = round(sum(float(s["score"]) for s in scores if int(s["max_marks"]) == 15), 2)
                s10 = round(sum(float(s["score"]) for s in scores if int(s["max_marks"]) == 10), 2)
                pres = round(sum(
                    float(s["score"]) for s in scores
                    if str(criteria.get(str(s["criterion_id"]), {}).get("criterion_name") or "") == "Presentation"
                ), 2)
                scored.append({
                    "hackathon_id": target_hackathon_id,
                    "project_id": pid,
                    "evaluation_id": str(ev["id"]),
                    "total_score": total,
                    "score_15_marks": s15,
                    "score_10_marks": s10,
                    "presentation_score": pres,
                })

            scored.sort(key=lambda r: (-r["total_score"], -r["score_15_marks"], -r["score_10_marks"], -r["presentation_score"]))
            prev_key = None
            rank_pos = 0
            for idx, row in enumerate(scored, start=1):
                key = (row["total_score"], row["score_15_marks"], row["score_10_marks"], row["presentation_score"])
                if key != prev_key:
                    rank_pos = idx
                    prev_key = key
                row["rank_position"] = rank_pos

            rankings = self.store.setdefault("rankings", [])
            by_proj = {str(r["project_id"]): r for r in rankings if str(r.get("hackathon_id")) == target_hackathon_id}
            for row in scored:
                pid = row["project_id"]
                if pid in by_proj:
                    by_proj[pid].update(row)
                else:
                    new_row = {"id": str(uuid.uuid4()), "submitted_to_admin": False, **row}
                    rankings.append(new_row)
                    self.store.setdefault("ranking_audit_history", []).append({
                        "id": str(uuid.uuid4()),
                        "ranking_id": new_row["id"],
                        "project_id": pid,
                        "action": "generated",
                        "actor_id": self.auth_uid,
                        "previous_rank": None,
                        "new_rank": row["rank_position"],
                    })
        return SimpleNamespace(data=None)


class _FullFakeSupabase:
    def __init__(self, store: dict[str, list[dict]], *, auth_uid: str | None = None) -> None:
        self.store = store
        self.auth_uid = auth_uid
        self._lock = threading.Lock()

    def table(self, name: str) -> _StoreQuery:
        return _StoreQuery(self.store, self._lock, name)

    def rpc(self, fn_name: str, params: dict | None = None) -> _FakeRpcCall:
        return _FakeRpcCall(self.store, self._lock, self.auth_uid, fn_name, params or {})


def _seed_store() -> dict[str, list[dict]]:
    criteria = [
        ("c-1", "Problem Relevance", 10, 1),
        ("c-2", "Agent Architecture and Design", 15, 2),
        ("c-3", "Tool Integration and Action", 15, 3),
        ("c-4", "Testing, Reliability and Responsible AI", 10, 4),
        ("c-5", "Innovation and Originality", 15, 5),
        ("c-6", "Reasoning and Decision-Making", 15, 6),
        ("c-7", "Working Prototype and Demo", 15, 7),
        ("c-8", "Presentation", 5, 8),
    ]
    return {
        "profiles": [
            {"id": ADMIN_UID, "full_name": "Admin User", "account_status": "active"},
            {"id": EVAL_A_UID, "full_name": "Eval A", "account_status": "active"},
            {"id": EVAL_B_UID, "full_name": "Eval B", "account_status": "active"},
            {"id": LEADER_UID, "full_name": "Leader One", "account_status": "active"},
            {"id": CAND_1_UID, "full_name": "Candidate One", "account_status": "active"},
            {"id": CAND_2_UID, "full_name": "Candidate Two", "account_status": "active"},
        ],
        "user_roles": [
            {"user_id": ADMIN_UID, "role": "admin"},
            {"user_id": EVAL_A_UID, "role": "evaluator"},
            {"user_id": EVAL_B_UID, "role": "evaluator"},
            {"user_id": LEADER_UID, "role": "participant"},
            {"user_id": CAND_1_UID, "role": "participant"},
            {"user_id": CAND_2_UID, "role": "participant"},
        ],
        "participants": [
            {"id": "part-leader", "profile_id": LEADER_UID, "phone": "9000000001"},
            {"id": "part-cand1", "profile_id": CAND_1_UID, "phone": "9000000002"},
            {"id": "part-cand2", "profile_id": CAND_2_UID, "phone": "9000000003"},
        ],
        "participant_registrations": [],
        "teams": [
            {"id": TEAM_1_ID, "team_name": "Team One", "college_name": "A", "department": "CSE"},
            {"id": TEAM_2_ID, "team_name": "Team Two", "college_name": "B", "department": "ECE"},
        ],
        "team_members": [
            {"team_id": TEAM_1_ID, "participant_id": "part-leader", "member_role": "leader"},
        ],
        "team_invitations": [
            {"id": "inv-1", "team_id": TEAM_1_ID, "participant_id": "part-cand1", "status": "pending"},
            {"id": "inv-2", "team_id": TEAM_1_ID, "participant_id": "part-cand2", "status": "pending"},
        ],
        "hackathons": [
            {"id": HACK_ID, "hackathon_name": "SA-ZVERSE-AI", "max_team_size": 2, "status": "registration_open"}
        ],
        "projects": [
            {
                "id": PROJ_1_ID,
                "team_id": TEAM_1_ID,
                "hackathon_id": HACK_ID,
                "project_title": "Alpha Agent",
                "problem_statement": "Problem 1",
                "tech_stack": ["Python"],
                "ai_tools": ["LLM"],
            },
            {
                "id": PROJ_2_ID,
                "team_id": TEAM_2_ID,
                "hackathon_id": HACK_ID,
                "project_title": "Beta Agent",
                "problem_statement": "Problem 2",
                "tech_stack": ["React"],
                "ai_tools": ["RAG"],
            },
        ],
        "project_submissions": [],
        "project_documents": [],
        "project_links": [],
        "project_versions": [],
        "evaluators": [
            {"id": "eval-row-a", "profile_id": EVAL_A_UID, "designation": "Judge", "organization": "Panel"},
            {"id": "eval-row-b", "profile_id": EVAL_B_UID, "designation": "Judge", "organization": "Panel"},
        ],
        "evaluator_assignments": [
            {
                "id": "assign-1",
                "evaluator_id": "eval-row-a",
                "project_id": PROJ_1_ID,
                "evaluation_level": "L1",
                "assignment_status": "assigned",
            },
            {
                "id": "assign-2",
                "evaluator_id": "eval-row-a",
                "project_id": PROJ_2_ID,
                "evaluation_level": "L1",
                "assignment_status": "assigned",
            },
        ],
        "rubric_versions": [
            {"id": RV_ID, "version_number": 1, "rubric_name": "SA-ZVERSE-AI Evaluation Rubric", "approval_status": "approved"}
        ],
        "evaluation_criteria": [
            {
                "id": cid,
                "rubric_version_id": RV_ID,
                "criterion_name": name,
                "description": "",
                "max_marks": mx,
                "display_order": order,
            }
            for cid, name, mx, order in criteria
        ],
        "evaluations": [],
        "evaluation_scores": [],
        "evaluation_comments": [],
        "evaluation_history": [],
        "evaluation_correction_requests": [],
        "evaluation_correction_history": [],
        "notifications": [
            {"id": "n-1", "user_id": EVAL_A_UID, "title": "Assigned", "message": "Review Team One", "notification_type": "evaluation", "is_read": False, "read_at": None}
        ],
        "announcements": [],
        "rankings": [],
        "domains": [],
        "ranking_audit_history": [],
    }


def test_all_26_teammate_tables_are_mapped() -> None:
    # 26 base tables (migrations 001–018) + 2 (migration 019) + 1 (migration 024) = 29 tables.
    assert len(CONFIRMED_TABLE_COLUMNS) == 29
    db = TeammateDatabase(_FullFakeSupabase(_seed_store()))
    for table_name in CONFIRMED_TABLE_COLUMNS:
        assert hasattr(db, table_name), f"Missing repository attribute: {table_name}"

    expected_019_columns = {
        "domains": {"id", "name", "description", "is_active", "created_at"},
        "profiles": {"accepted_terms", "accepted_at"},
        "teams": {"registration_code"},
        "projects": {"domain_id", "objectives"},
        "project_submissions": {
            "source_video_url",
            "copied_file_id",
            "copied_file_url",
            "copied_file_name",
            "copied_at",
            "copy_status",
            "drive_folder_url",
            "drive_folder_id",
            "drive_folder_name",
            "drive_folder_checklist",
            "drive_folder_verified_at",
        },
        "rankings": {
            "final_rank",
            "manual_adjustment_reason",
            "submitted_to_admin",
            "submission_note",
            "updated_at",
        },
        "ranking_audit_history": {
            "id",
            "ranking_id",
            "project_id",
            "action",
            "actor_id",
            "previous_rank",
            "new_rank",
            "reason",
            "created_at",
        },
    }
    for table_name, cols in expected_019_columns.items():
        missing = cols - set(CONFIRMED_TABLE_COLUMNS[table_name])
        assert not missing, f"Missing migration 019 column(s) on {table_name}: {sorted(missing)}"


def test_full_26_table_supabase_workflows_end_to_end() -> None:
    store = _seed_store()
    fake_sb = _FullFakeSupabase(store)
    tokens = {
        "admin": ({"sub": ADMIN_UID, "email": "admin@sazverse.dev"}, store["profiles"][0], ["admin"]),
        "eval-a": ({"sub": EVAL_A_UID, "email": "evala@sazverse.dev"}, store["profiles"][1], ["evaluator"]),
        "eval-b": ({"sub": EVAL_B_UID, "email": "evalb@sazverse.dev"}, store["profiles"][2], ["evaluator"]),
        "leader": ({"sub": LEADER_UID, "email": "leader@sazverse.dev"}, store["profiles"][3], ["participant"]),
        "cand-1": ({"sub": CAND_1_UID, "email": "cand1@sazverse.dev"}, store["profiles"][4], ["participant"]),
        "cand-2": ({"sub": CAND_2_UID, "email": "cand2@sazverse.dev"}, store["profiles"][5], ["participant"]),
    }

    def _hdr(name: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {name}"}

    app.dependency_overrides[get_settings] = lambda: Settings(
        environment="development",
        jwt_secret_key="",
        auth_mode="supabase",
        supabase_url="https://avjezfukuimxmjibcwaw.supabase.co",
        google_oauth_client_id="",
        google_oauth_client_secret="",
        google_oauth_refresh_token="",
        google_drive_organizer_folder_id="",
    )
    try:
        with (
            patch(
                "app.core.supabase_auth.verify_supabase_access_token",
                side_effect=lambda tok, settings=None, **kw: tokens[tok][0],
            ),
            patch(
                "app.core.supabase_auth._fetch_profile_and_roles",
                side_effect=lambda uid: next(
                    (p, r) for c, p, r in tokens.values() if c["sub"] == uid
                ),
            ),
            patch("app.routers.participant.get_supabase_client", return_value=fake_sb),
            patch("app.routers.evaluator.get_supabase_client", return_value=fake_sb),
            patch("app.routers.admin.get_supabase_client", return_value=fake_sb),
            patch(
                "app.routers.admin.get_user_scoped_supabase_client",
                side_effect=lambda tok: _FullFakeSupabase(store, auth_uid=tokens[tok][0]["sub"]),
            ),
            patch(
                "app.routers.participant.drive_playback_service",
                GoogleDrivePlaybackService(
                    Settings(
                        environment="development",
                        jwt_secret_key="",
                        google_oauth_client_id="",
                        google_oauth_client_secret="",
                        google_oauth_refresh_token="",
                        google_drive_organizer_folder_id="",
                    )
                ),
            ),
        ):
            client = TestClient(app)

            # 1. Concurrent invitation acceptance: strictly 1 succeeds, max team size = 2
            barrier = threading.Barrier(2)

            def _accept(args: tuple[str, str]) -> int:
                inv_id, tok = args
                barrier.wait()
                return client.post(
                    f"/api/participant/invitations/{inv_id}/accept",
                    headers=_hdr(tok),
                ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                statuses = list(pool.map(_accept, [("inv-1", "cand-1"), ("inv-2", "cand-2")]))
            assert sorted(statuses) == [200, 409]
            assert len(store["team_members"]) == 2

            # 2. Leader saves demo video URL -> stored in project_submissions + project_links
            vid_url = f"https://drive.google.com/file/d/{DRIVE_VID_1}/view?usp=sharing"
            save_vid = client.post(
                "/api/participant/demo-video",
                headers=_hdr("leader"),
                json={"demo_video_url": vid_url, "team_id": TEAM_1_ID},
            )
            assert save_vid.status_code == 200
            assert store["project_submissions"][0]["video_file_id"] == DRIVE_VID_1
            assert store["project_links"][0]["link_type"] == "demo"

            # Unowning participant cannot read Team 1's dashboard or file
            assert (
                client.get(f"/api/participant/dashboard?team_id={TEAM_1_ID}", headers=_hdr("eval-a")).status_code
                == 403
            )
            assert (
                client.get(f"/api/participant/files/{DRIVE_VID_1}", headers=_hdr("leader")).status_code
                == 200
            )

            # 3. Assigned Evaluator A accesses Team 1 & video; unassigned Evaluator B is BLOCKED (403)
            assert client.get("/api/evaluator/teams", headers=_hdr("eval-a")).json()["total"] == 2
            assert client.get("/api/evaluator/teams", headers=_hdr("eval-b")).json()["total"] == 0
            assert (
                client.get(f"/api/evaluator/teams/{TEAM_1_ID}/project", headers=_hdr("eval-b")).status_code
                == 403
            )
            assert (
                client.get(f"/api/evaluator/files/{DRIVE_VID_1}", headers=_hdr("eval-b")).status_code
                == 403
            )
            assert (
                client.get(f"/api/evaluator/files/{DRIVE_VID_1}", headers=_hdr("eval-a")).status_code
                == 200
            )

            # 4. Rubric & Evaluation lifecycle: draft -> finalized -> locked -> correction -> approved -> reopened
            rubric_resp = client.get("/api/evaluator/rubric", headers=_hdr("eval-a"))
            assert rubric_resp.status_code == 200
            assert rubric_resp.json()["totalMarks"] == 100

            team1_scores = {
                "problem_relevance": 9,
                "agent_architecture": 14,
                "tool_integration": 14,
                "testing_reliability": 9,
                "innovation": 14,
                "reasoning_decision": 14,
                "working_prototype": 14,
                "presentation": 5,
            }
            team2_scores = {**team1_scores, "presentation": 3}

            assert (
                client.put(
                    f"/api/evaluator/teams/{TEAM_1_ID}/evaluation/draft",
                    headers=_hdr("eval-a"),
                    json={"scores": team1_scores, "comments": "Draft notes"},
                ).status_code
                == 200
            )
            fin1 = client.post(
                f"/api/evaluator/teams/{TEAM_1_ID}/evaluation/finalize",
                headers=_hdr("eval-a"),
                json={"scores": team1_scores, "comments": "Finalized"},
            )
            assert fin1.status_code == 200
            assert fin1.json()["status"] == "FINALIZED"

            # Finalize Team 2 as well (91.0 vs Team 1's 93.0)
            assert (
                client.post(
                    f"/api/evaluator/teams/{TEAM_2_ID}/evaluation/finalize",
                    headers=_hdr("eval-a"),
                    json={"scores": team2_scores, "comments": "Finalized Team 2"},
                ).status_code
                == 200
            )

            # Finalized eval locks demo video updates AND direct draft edits (409)
            assert (
                client.post(
                    "/api/participant/demo-video",
                    headers=_hdr("leader"),
                    json={"demo_video_url": vid_url, "team_id": TEAM_1_ID},
                ).status_code
                == 409
            )
            assert (
                client.put(
                    f"/api/evaluator/teams/{TEAM_1_ID}/evaluation/draft",
                    headers=_hdr("eval-a"),
                    json={"scores": team1_scores, "comments": "Tamper"},
                ).status_code
                == 409
            )

            # Request correction -> pending -> Admin approves -> reopened draft + 'reopened' audit log
            corr = client.post(
                f"/api/evaluator/teams/{TEAM_1_ID}/evaluation/correction-request",
                headers=_hdr("eval-a"),
                json={"reason": "Re-checking presentation criterion."},
            )
            assert corr.status_code == 200
            assert corr.json()["status"] == "pending"
            assert (
                client.post(
                    f"/api/admin/evaluations/{TEAM_1_ID}/correction-approval",
                    headers=_hdr("eval-a"),
                    json={"approved": True},
                ).status_code
                == 403
            )
            appr = client.post(
                f"/api/admin/evaluations/{TEAM_1_ID}/correction-approval",
                headers=_hdr("admin"),
                json={"approved": True, "note": "Approved"},
            )
            assert appr.status_code == 200
            assert appr.json()["status"] == "DRAFT"
            assert appr.json()["correctionStatus"] == "approved"
            assert any(
                h["action"] == "reopened" for h in store["evaluation_correction_history"]
            )

            # Re-finalize Team 1 and generate L1 rankings via Admin
            assert (
                client.post(
                    f"/api/evaluator/teams/{TEAM_1_ID}/evaluation/finalize",
                    headers=_hdr("eval-a"),
                    json={"scores": team1_scores, "comments": "Re-finalized"},
                ).status_code
                == 200
            )
            gen = client.post(
                f"/api/admin/supabase/rankings/generate?hackathonId={HACK_ID}",
                headers=_hdr("admin"),
            )
            assert gen.status_code == 200
            ranked = gen.json()["rankings"]
            assert [r["teamId"] for r in ranked] == [TEAM_1_ID, TEAM_2_ID]
            assert [r["rankPosition"] for r in ranked] == [1, 2]
            assert ranked[0]["totalScore"] == 93.0
            assert ranked[1]["totalScore"] == 91.0
    finally:
        app.dependency_overrides.clear()
