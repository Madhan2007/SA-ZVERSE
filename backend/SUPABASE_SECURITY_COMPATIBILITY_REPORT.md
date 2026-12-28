# SA-ZVERSE-AI — Supabase Security Compatibility Report

**Target Database:** Teammate's shared Supabase project (`avjezfukuimxmjibcwaw`) — **not connected yet.**  
**Status:** Read-only review + application-side authorization guards prepared in [app/core/authorization.py](app/core/authorization.py). **No live SQL executed, no RLS disabled, no database modified.**

---

## 1. Risk Assessment of the 5 RLS Findings

| # | Finding | Risk | Impact & Mitigation |
|---|---|---|---|
| 1 | Evaluator read policies use broad `is_evaluator()` without checking `evaluator_assignments` | **HIGH** | Any authenticated evaluator querying Supabase directly (using their publishable-key JWT) can read **all** private projects/teams/files — including unassigned ones. **Mitigation:** tighten RLS to check `evaluator_assignments`, AND enforce `assert_evaluator_assigned_to_project()` / `filter_projects_for_user()` in FastAPI. |
| 2 | `project_documents` and `project_links` have multiple permissive `SELECT` policies | **HIGH** | Documents and demo-video links can expose private submissions across teams or to unassigned evaluators if any one permissive policy is overly broad. |
| 3 | PostgreSQL combines permissive RLS policies using **`OR`** | **HIGH** | Adding a strict policy (`PERMISSIVE`) alongside a broad `is_evaluator()` or `USING (true)` policy does **not** restrict access — `broad OR strict` evaluates to `broad`! Existing overly broad permissive policies must be **dropped or replaced** (or paired with `AS RESTRICTIVE` policies intentionally). |
| 4 | No policies shown on `evaluations`, `evaluation_scores`, `evaluator_assignments` | **MEDIUM (Fail-Closed for Clients; Bypassed by Backend)** | Because RLS is **enabled** on all 26 tables, having zero policies means **default-deny** for `anon` and `authenticated` client JWTs (safe against leaks, **but** any direct Supabase frontend read from those tables will return empty/denied). Meanwhile, the backend's `service_role` key bypasses RLS completely, so explicit FastAPI checks are mandatory. |
| 5 | FastAPI backend uses privileged `SUPABASE_SERVICE_ROLE_KEY` (bypasses RLS) | **CRITICAL (Architectural)** | **Every single backend route must enforce its own fail-closed role + ownership / assignment check in Python.** Never rely on RLS for FastAPI route protection. |

---

## 2. Complete Endpoint Authorization Matrix (All 33 Operations)

*(Verified verbatim from `app/routers/{auth,participant,evaluator,admin}.py`)*

### Auth Routes (`app/routers/auth.py`)
| Method & Path | Required Role | Current Code Guard | Teammate-Schema App Check Required |
|---|---|---|---|
| `POST /api/auth/login` | Public (legacy only) | Password verify + role match | Replaced by Supabase Auth when `VITE_AUTH_PROVIDER=supabase` |
| `POST /api/auth/signup` | Public (legacy only) | Forces `role="participant"` | Replaced by Supabase Auth signup (never accepts `admin`/`evaluator` role) |
| `POST /api/auth/password-reset` | Public | Non-enumerating stub | Replaced by Supabase Auth `resetPasswordForEmail` |
| `POST /api/auth/acceptance` | Any authenticated | `get_current_user` | Update only authenticated user's own record (`sub`) |
| `GET /api/auth/supabase/me` | Any Supabase-authed user w/ DB role | `supabase_auth.get_current_user` (JWKS / `SUPABASE_JWT_SECRET` + `user_roles` + `profiles.account_status`) | Complete — never trusts `user_metadata.role` |

### Participant Routes (`app/routers/participant.py`)
| Method & Path | Required Role | Current Code Guard | Teammate-Schema App Check Required |
|---|---|---|---|
| `GET /api/participant/domains` | Public | None (read-only domains) | Confirm public lookup table (`hackathons` / tracks) |
| `POST /api/participant/registration` | `participant` \| `admin` | `require_roles("participant", "admin")`, uses `current_user["id"]` as `leader_id` | Assert participant creates team owned by themselves via `team_members(participant_id, member_role)` |
| `POST /api/participant/demo-video` | `participant` \| `admin` | `require_roles` + `teams.leader_id == user.id` + eval lock `409` | Use `assert_participant_owns_team()` + evaluation lock on `evaluations` + `project_links` |
| `POST /api/participant/drive-folder` | `participant` \| `admin` | `require_roles` + `teams.leader_id == user.id` + eval lock `409` | Legacy route; same `assert_participant_owns_team()` guard if retained |
| `GET /api/participant/dashboard` | `participant` \| `admin` | `require_roles` + `teams.leader_id == user.id` | Use `assert_participant_owns_team()`; never leak other teams or evaluator scores |
| `GET /api/participant/files/{file_id}` | `participant` \| `admin` | `require_roles` + project match + `leader_id` check (`404`/`403`) | Use `assert_can_access_project_asset()` (`is_public=False`) |

### Evaluator Routes (`app/routers/evaluator.py`)
> **Key Gap on Legacy Code vs Shared DB:** In the legacy 7-table schema, no `evaluator_assignments` table exists, so all 19 routes currently check only `EVALUATOR_OR_ADMIN = require_roles("evaluator", "admin")`. **Before connecting to `avjezfukuimxmjibcwaw`, every project/team-scoped route below MUST enforce `evaluator_assignments` checks!**

| Method & Path | Required Role | Current Code Guard | Required Guard on Teammate Schema |
|---|---|---|---|
| `POST /api/evaluator/logout` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Role check (+ client `supabase.auth.signOut()`) |
| `GET /api/evaluator/me` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Own profile + role only |
| `GET /api/evaluator/notifications` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Filter strictly to assigned projects / user's own notifications |
| `GET /api/evaluator/stage-status` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Aggregate counts over assigned projects for evaluators; full for admin |
| `GET /api/evaluator/rubric` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Read-only active `rubric_versions` / `evaluation_criteria` |
| `GET /api/evaluator/dashboard-summary` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Scope counts via `filter_projects_for_user()` |
| `GET /api/evaluator/teams` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Filter via `filter_teams_for_user()` (`assigned_team_ids`) |
| `GET /api/evaluator/teams/{team_id}/project` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | `assert_evaluator_assigned_to_team()` / `assert_evaluator_assigned_to_project()` |
| `GET /api/evaluator/teams/{team_id}/evaluation` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | `assert_evaluator_assigned_to_project()` (own assignment only unless admin) |
| `GET /api/evaluator/teams/{team_id}/evaluation-detail` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | `assert_evaluator_assigned_to_project()` |
| `PUT /api/evaluator/teams/{team_id}/evaluation/draft` | Assigned `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` + lock `409` | `assert_can_modify_evaluation()` (blocks other evaluators `403` + locked `409`) |
| `POST /api/evaluator/teams/{team_id}/evaluation/finalize` | Assigned `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` + lock `409` | `assert_can_modify_evaluation()` |
| `POST /api/evaluator/teams/{team_id}/evaluation/correction-request` | Assigned `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` + status `409` | Verify `assigned_evaluator_user_id == current_user["id"]` (or admin) before filing request! |
| `GET /api/evaluator/rankings` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Confirm policy: evaluators see assigned projects or finalized rankings only |
| `GET /api/evaluator/ranking-history` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Filter history to assigned projects (unless admin) |
| `PATCH /api/evaluator/rankings/{team_id}/adjust` | Lead `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` + gate checks | Restrict to admin or explicitly authorized evaluator assignment |
| `POST /api/evaluator/rankings/submit` | Lead `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` + gate checks | Confirm multi-evaluator policy before enabling for non-admin evaluators |
| `GET /api/evaluator/history` | `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` | Filter rows via `filter_teams_for_user()` |
| `GET /api/evaluator/files/{file_id}` | Assigned `evaluator` \| `admin` | `EVALUATOR_OR_ADMIN` + registered file check | `assert_can_access_project_asset()` (`assigned_project_ids`, `is_public=False`) |

### Admin Routes (`app/routers/admin.py`)
| Method & Path | Required Role | Current Code Guard | Teammate-Schema App Check Required |
|---|---|---|---|
| `GET /api/admin/dashboard` | `admin` only | `require_roles("admin")` | Use `require_admin` + `.range()` pagination (`fetch_all_rows`) |
| `POST /api/admin/evaluations/{team_id}/correction-approval` | `admin` only | `require_roles("admin")` | Use `require_admin` + `assert_can_modify_evaluation(..., allow_admin_override_lock=True)` |

---

## 3. Application-Side Authorization Layer Prepared

Created [app/core/authorization.py](app/core/authorization.py) (tested offline in [tests/test_authorization_guards.py](tests/test_authorization_guards.py)) with fail-closed guards:
- `assert_participant_owns_team` / `assert_participant_owns_project`
- `assert_evaluator_assigned_to_project` / `assert_evaluator_assigned_to_team`
- `assert_can_access_project_asset` (for `project_documents`, `project_links`, and Drive videos — ignores broad `OR`-combined RLS and compensates for service-role bypass)
- `assert_can_modify_evaluation` (enforces both `assigned_evaluator_user_id` ownership and `finalized`/`correction_requested` locks)
- `filter_teams_for_user` / `filter_projects_for_user`
- `fail_closed_assignments_unconfigured` (raises HTTP `503` instead of allowing all if `evaluator_assignments` isn't wired yet)

Existing legacy routers were **not** broken or altered because `evaluator_assignments` does not exist in the legacy 7-table schema; wire these guards directly into the teammate-schema adapters during cutover.

---

## 4. Draft RLS Policy Changes for Teammate Approval ONLY

> **DO NOT EXECUTE YET.** Placeholders like `<evaluator_user_fk>` and `<project_fk>` **must** be replaced with the exact column names returned by [app/repositories/schema_inspector_queries.sql](app/repositories/schema_inspector_queries.sql). Never disable RLS.

1. **Drop overly broad `is_evaluator()` permissive `SELECT` policies** on private tables (`projects`, `teams`, `team_members`, `project_documents`, `project_links`) — because PostgreSQL combines permissive policies with **`OR`**, leaving even one broad `is_evaluator()` policy active completely defeats stricter assignment policies!
2. **Replace with ONE consolidated least-privilege `SELECT` policy per table** (or pair with an explicit `AS RESTRICTIVE` policy where appropriate):
   ```sql
   -- DRAFT CONCEPT — replace placeholder column/helper names after schema inspection!
   -- On public.projects (and similarly on project_documents / project_links via project_id):
   DROP POLICY IF EXISTS "<broad_evaluator_select_policy>" ON public.projects;
   CREATE POLICY "projects_select_scoped"
     ON public.projects
     FOR SELECT
     TO authenticated
     USING (
       public.is_admin()
       OR EXISTS (
         SELECT 1 FROM public.team_members tm
         JOIN public.participants p ON p.id = tm.participant_id
         WHERE tm.team_id = projects.team_id
           AND p.<auth_user_id_col> = auth.uid()
       )
       OR EXISTS (
         SELECT 1 FROM public.evaluator_assignments ea
         WHERE ea.<project_id_col> = projects.id
           AND ea.<evaluator_user_id_col> = auth.uid()
       )
     );
   ```
   *(For `project_documents` and `project_links`, drop **all** duplicate permissive `SELECT` policies and replace with a single `SELECT` policy joining `projects` with the exact same admin / owning-team / assigned-evaluator check above!)*
3. **Add explicit policies on the 3 policy-less tables** (currently default-deny for non-service-role clients):
   - `evaluator_assignments`: `SELECT` for `admin` or owning evaluator (`<evaluator_user_id_col> = auth.uid()`); `INSERT`/`UPDATE`/`DELETE` for `admin` only.
   - `evaluations`: `SELECT` for `admin` or assigned evaluator via `assignment_id` join (never let participants read raw draft evaluator rows before publication!); `INSERT`/`UPDATE` for `admin` or assigned evaluator only while `evaluation_status` is not locked (`finalized` / `correction_requested`).
   - `evaluation_scores`: `SELECT`/`INSERT`/`UPDATE` scoped via `evaluations` → `evaluator_assignments` matching `auth.uid()` (or `admin`).
4. **Keep `user_roles` immutable from client roles**: `SELECT` allowed only for `user_id = auth.uid()` (or `admin`); `INSERT`/`UPDATE`/`DELETE` restricted to `admin` / `service_role` only.
5. **Confirm `auth.users` signup trigger**: verify it inserts only `'participant'` (never reading a role from `raw_user_meta_data`).

---

## 5. Teammate Approval Checklist Before Live Cutover

- [ ] Run read-only [app/repositories/schema_inspector_queries.sql](app/repositories/schema_inspector_queries.sql) and share exact column names + existing policy names on `projects`, `project_documents`, `project_links`, `participants`, `evaluator_assignments`, `evaluations`, `evaluation_scores`.
- [ ] Review & approve consolidation of permissive `SELECT` policies on `project_documents` and `project_links` (fixing the PostgreSQL `OR` override risk).
- [ ] Review & approve removal/tightening of broad `is_evaluator()` read policies.
- [ ] Review & approve explicit RLS policies on `evaluator_assignments`, `evaluations`, and `evaluation_scores`.
- [ ] Confirm evaluator permissions for `rankings` (`GET`, `adjust`, `submit`) when multiple evaluators exist.
- [ ] Keep RLS enabled on all 26 tables throughout and after cutover.
