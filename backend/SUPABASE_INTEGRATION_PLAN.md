# SA-ZVERSE-AI → Teammate Supabase Integration Plan

**Target Supabase Project Ref:** `avjezfukuimxmjibcwaw` (`https://avjezfukuimxmjibcwaw.supabase.co` — verify before connecting)  
**Deprecated Old Project Ref (DO NOT USE):** `gpejmqyckrvuizpvmdsm`  
**Status:** Preparation completed offline. **No live Supabase connection was made.** Existing legacy FastAPI JWT flows and routes remain intact (`AUTH_MODE=legacy`, `VITE_AUTH_PROVIDER=fastapi`).

---

## 1. What Was Prepared

### Backend (`sa-zverse-ai-backend`)
- [app/core/supabase_auth.py](app/core/supabase_auth.py): Cryptographic Supabase Auth Bearer token verification (`PyJWKClient` JWKS for `ES256`/`ES384`/`RS256`/`RS384`/`EdDSA`, plus optional separate `SUPABASE_JWT_SECRET` for legacy `HS256` — **never** falls back to FastAPI's `JWT_SECRET_KEY`). Validates signature, `exp`, `iss`, `aud`, and UUID `sub`, resolves authoritative roles from `public.user_roles` (never `user_metadata.role`), checks `profiles.account_status`, and exports `get_current_user`, `require_participant`, `require_evaluator`, `require_admin`, and `require_roles`.
- [app/routers/auth.py](app/routers/auth.py): Added `GET /api/auth/supabase/me` protected by Supabase Auth verification (existing `/login`, `/signup`, `/password-reset`, and `/acceptance` routes remain untouched).
- [app/core/config.py](app/core/config.py): Added optional `AUTH_MODE`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_JWT_AUDIENCE`, `SUPABASE_JWKS_URL`, and `SUPABASE_JWT_SECRET` settings plus `supabase_issuer` and `effective_supabase_jwks_url`.
- [app/repositories/teammate_schema.py](app/repositories/teammate_schema.py): Repository facade (`TeammateDatabase`) strictly restricted to confirmed columns on `profiles`, `user_roles`, `teams`, `team_members`, `projects`, `evaluations`, and `rankings`, plus `fetch_all_rows()` (`.range()` pagination avoiding PostgREST's 1,000-row cap for 300+ teams). All 19 unconfirmed tables explicitly raise `SchemaVerificationRequired` rather than guessing columns.
- [app/repositories/schema_inspector_queries.sql](app/repositories/schema_inspector_queries.sql): Read-only `SELECT` queries to run in the teammate's Supabase SQL Editor before wiring writes.
- [.gitignore](.gitignore): Prevents accidentally committing `.env`, `.venv/`, caches, or `uploads/`.
- [.env.example](.env.example) & [frontend.env.example](frontend.env.example): Documented new optional variables without touching active `.env` files or exposing secrets.

### Frontend (`SA-ZVERSE-AI-COMBINED/frontend`)
- `src/lib/supabaseClient.js`: Safe lazy `@supabase/supabase-js` client reading `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` (Vite project verified via `package.json`). Blocks placeholder values and refuses privileged `sb_secret_*` keys.
- `src/services/supabaseAuthService.js`: Reusable Supabase Auth helpers for participant signup (never assigns admin/evaluator roles), login with authoritative backend/RLS role check, logout, session restoration, token refresh, auth state listener, and password reset email.
- `src/services/entryService.js` & `src/context/EntryFlowContext.jsx`: Opt-in routing when `VITE_AUTH_PROVIDER=supabase` (preserves all existing UI, colors, layouts, routes, and default `fastapi` mode).

---

## 2. Schema Incompatibility Matrix (Original 7 Tables vs Teammate DB)

| Original Backend Query / Table | Original Columns Used | Teammate Equivalent | Exact Incompatibility / Blocker |
|---|---|---|---|
| `users` (`auth.py`, `admin.py`, `evaluator.py`) | `id`, `email`, `username`, `password_hash`, `full_name`, `role`, `accepted_terms`, `accepted_at` | `auth.users` + `profiles` + `user_roles` | No `password_hash`, `username`, `email`, or `accepted_terms` on `profiles`. Roles live in `user_roles(user_id, role)`. Need to confirm whether `accepted_terms` lives in `participants`/`participant_registrations` or requires a column. |
| `domains` (`participant.py`, `evaluator.py`, `admin.py`) | `id`, `name`, `description` | No `domains` table listed (`hackathons` exists) | Must confirm where project domain/track options are stored (`hackathons`? `projects`? enum? lookup table?). |
| `teams` (`participant.py`, `evaluator.py`, `admin.py`) | `leader_id`, `domain_id`, `stage_status`, `team_size`, `leader_name`, `leader_email`, `leader_phone`, `registration_code` | `teams(id, team_name, college_name, department, created_at, updated_at)` | `teams` lacks `leader_id`, `domain_id`, `stage_status`, `team_size`, `leader_*`, and `registration_code`. Leader role likely derives from `team_members.member_role` joined via `participants` / `participant_registrations` — **needs SQL inspection**. |
| `team_members` (`participant.py`, `evaluator.py`, `admin.py`) | `id`, `team_id`, `name`, `email`, `phone` | `team_members(team_id, participant_id, member_role, joined_at)` | Normalized FK (`participant_id`) instead of denormalized `name`/`email`/`phone`. Need exact `participants` columns and `member_role` enum/check values (`leader` vs `member`?). |
| `projects` (`participant.py`, `evaluator.py`, `admin.py`) | `objectives`, `technologies`, `github_url`, `demo_video_url`, `drive_file_id`, `architecture_image`, `documentation`, `supporting_files` | `projects(id, team_id, hackathon_id, project_title, description, problem_statement, solution, tech_stack[], ai_tools[])` + `project_submissions`, `project_versions`, `project_documents`, `project_links` | No `objectives`, `technologies`, `github_url`, `demo_video_url`, `drive_file_id`, or JSONB attachment columns on `projects`. Drive video URLs & organizer copy metadata likely belong in `project_links` / `project_documents` — **needs SQL inspection**. |
| `evaluations` (`evaluator.py`, `admin.py`, `participant.py`) | `team_id`, `evaluator_id`, `scores` (jsonb), `status`, `comments`, `correction_reason` | `evaluations(id, assignment_id, rubric_version_id, evaluation_status, total_score, finalized_at)` + `evaluator_assignments`, `evaluation_scores`, `evaluation_criteria`, `evaluation_comments`, `evaluation_history`, `evaluation_correction_requests`, `evaluation_correction_history`, `rubric_versions` | Fully normalized! Evaluations link to `assignment_id` (not `team_id` directly), criteria scores live in `evaluation_scores`, comments in `evaluation_comments`, and correction requests in `evaluation_correction_requests`. Need exact column/FK/status enum details before migrating routers. |
| `rankings` (`evaluator.py`, `admin.py`, `participant.py`) | `team_id`, `provisional_rank`, `final_rank`, `manual_adjustment_reason`, `submitted_to_admin`, `submission_note`, `updated_at` | `rankings(id, hackathon_id, project_id, evaluation_id, rank_position, total_score, score_15_marks, score_10_marks, presentation_score, created_at)` | Uses `project_id` + `evaluation_id` + `rank_position` (not `team_id`/`provisional_rank`/`final_rank`). Missing columns for `manual_adjustment_reason`, `submitted_to_admin`, and `submission_note` — confirm whether another table tracks submission/audit state. |
| `announcements`, `notifications` | Previously derived in Python memory | `announcements`, `notifications` tables exist | Columns/FKs unconfirmed; run inspector SQL before wiring. |

---

## 3. Account Migration Notes

- Existing custom `users.password_hash` bcrypt accounts **cannot** automatically log in through Supabase Auth without being created in Supabase Auth (`auth.users`) or imported via Supabase Admin API / password reset flow.
- For **new** participants, Supabase Auth handles signup, email confirmation, password hashing, session refresh, and password reset emails natively.
- Existing `admin` and `evaluator` accounts must be created inside Supabase Auth by the project owner and granted rows in `public.user_roles` (`admin` / `evaluator`). Public signup must **never** be allowed to write `admin` or `evaluator` rows into `user_roles`.
- Confirm whether a database trigger already auto-creates `profiles` and assigns `user_roles = 'participant'` on `auth.users` signup (covered by Query #5 in `schema_inspector_queries.sql`).

---

## 4. Remaining Blockers Before Live Router Cutover

### Live Integration Completed Offline (No Live Connection Made)
- `app/core/auth.py` now dispatches `get_current_user` and `require_roles` to `app/core/supabase_auth.py` when `AUTH_MODE=supabase` (and stays 100% legacy when `AUTH_MODE=legacy`).
- `app/routers/auth.py` disables legacy `/login`, `/signup`, and `/password-reset` with HTTP `410` in `AUTH_MODE=supabase`, and fails closed (`503`) on `/acceptance` until `accepted_terms` storage is confirmed.
- `app/routers/participant.py` rejects `> 2` participants (`422`) even in `AUTH_MODE=supabase` and fails closed (`503`) on routes requiring unconfirmed teammate tables (`participants`, `participant_registrations`, `hackathons`, `project_links`, `project_documents`, `team_invitations`, etc.).
- `app/routers/evaluator.py` allows `/me` and `/logout` from verified Supabase Auth identity, and fails closed (`503`) on all 17 data/file/scoring/ranking routes for both evaluators (`fail_closed_assignments_unconfigured`) and admins (`assert_supabase_schema_ready`) so unassigned private projects can never leak.
- `app/routers/admin.py` fails closed (`503`) on `/dashboard` and `/evaluations/{team_id}/correction-approval` in `AUTH_MODE=supabase`, and adds `GET /api/admin/supabase/summary` (admin-only, confirmed columns ONLY, `.range()` paginated across 300+ teams, reporting `teamsExceedingMaxSize` against `MAX_TEAM_SIZE = 2`).
- `app/repositories/teammate_schema.py` adds `REQUIRED_SCHEMA_DETAILS`, `TeamMembersRepository.count_for_team` / `get_team_ids_for_participant`, `EvaluationsRepository.list_by_assignment_ids`, `RankingsRepository.list_all`, and `TeammateDatabase.get_confirmed_overview()`.
- Frontend cutover hardening (`supabaseAuthService.js`, `entryService.js`, `EntryFlowContext.jsx`, `EvaluatorAuthContext.jsx`): disables dev mock fallbacks when `VITE_AUTH_PROVIDER=supabase`, enforces `BLOCKED_ACCOUNT_STATUSES` in RLS fallback, stops hardcoding `acceptedTerms: true`, clears stale Supabase sessions on restore failure, and routes standalone `/evaluator/login` through Supabase Auth without altering UI layout.

### Exact Missing Schema Details Needed From `avjezfukuimxmjibcwaw`
Run read-only [app/repositories/schema_inspector_queries.sql](app/repositories/schema_inspector_queries.sql) and provide structure-only results (no keys, no user data) for these **19 unconfirmed tables**:
- `participants` — PK, auth user FK (`user_id`/`profile_id`?), email, phone, college/dept, `accepted_terms`?
- `participant_registrations` — FKs to participant/team/hackathon, status, timestamps, `accepted_terms`?
- `evaluators` — PK, auth user FK, designation/organization, active flag
- `hackathons` — PK, name/slug, domain/track mapping (no `domains` table exists), stage/date fields
- `team_invitations` — PK, `team_id` FK, invited user/email columns, status enum, `expires_at`, accepted/responded timestamp
- `project_submissions`, `project_versions` — FKs to `project_id`/`team_id`, status, version snapshot, timestamps
- `project_documents`, `project_links` — FKs to `project_id`, category/link_type, Drive URL/ID/organizer copy metadata, public visibility flag, **all existing RLS SELECT policies** (must consolidate duplicates due to PostgreSQL `OR` combination)
- `evaluator_assignments` — PK, evaluator FK, project/team FK, status, unique constraint, **RLS policies** (currently 0)
- `evaluation_scores`, `evaluation_criteria`, `evaluation_comments`, `evaluation_history`, `evaluation_correction_requests`, `evaluation_correction_history`, `rubric_versions` — FKs, scoring criteria totals (=100), status enums, admin approval columns, **RLS policies** (currently 0 on `evaluations` & `evaluation_scores`)
- `announcements`, `notifications` — recipient/audience FKs, title/body, read/published timestamps
- **Enum/CHECK values**: `team_members.member_role` (exact strings for leader vs member), `evaluations.evaluation_status`, `profiles.account_status`, and `user_roles.role`.
- **Triggers & Auth**: confirm `auth.users` signup trigger inserts only `'participant'`, and confirm whether `avjezfukuimxmjibcwaw` signs JWTs with asymmetric JWKS (`ES256`/`RS256`) or legacy `HS256` (`SUPABASE_JWT_SECRET`).
- **Database-level max team size (2) enforcement**: review and approve [app/repositories/draft_team_size_limit.sql](app/repositories/draft_team_size_limit.sql) (NOT executed yet) so concurrent cross-worker/direct-client writes cannot exceed 2 participants per team.
- **Ranking policy confirmation**: confirm multi-evaluator ranking aggregation, `adjust`/`submit` permissions, and where `manual_adjustment_reason` / `submitted_to_admin` state lives.

---

## 5. Safe Cutover Checklist (When Ready Later)

- [ ] Confirm `https://avjezfukuimxmjibcwaw.supabase.co` matches the teammate's project settings.
- [ ] Run read-only `schema_inspector_queries.sql` and finalize the 19 unconfirmed repository definitions.
- [ ] Verify RLS allows authenticated users to read their own `user_roles` / `profiles` (or rely strictly on `/api/auth/supabase/me`).
- [ ] Confirm `auth.users` trigger assigns only `'participant'` (never `'admin'`/`'evaluator'`).
- [ ] Set backend `.env`: `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `AUTH_MODE=supabase` (and `SUPABASE_JWT_SECRET` only if legacy HS256).
- [ ] Set frontend `.env`: `VITE_AUTH_PROVIDER=supabase`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` (never service-role key).
- [ ] Keep Google Drive OAuth variables configured on backend only and confirm consent screen publishing status is **In Production**.
- [ ] Test end-to-end with one participant, one evaluator, and one admin account before opening to ~300 participants.
