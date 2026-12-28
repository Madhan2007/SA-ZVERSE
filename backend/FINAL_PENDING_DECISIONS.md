# SA-ZVERSE-AI — Final Pending Decisions & Phase 2 Checklist

**Target Supabase Project Ref:** `avjezfukuimxmjibcwaw`  
**Classification Legend:** `Confirmed` | `Requires teammate approval` | `Requires code changes` | `Requires database migration` | `Requires live verification`

---

## 1. Schema Fields Missing from the Teammate's 26-Table Database

| Missing Field / Table | Legacy Backend Usage | Classification |
|---|---|---|
| `public.domains` (and `projects.domain_id`) | `GET /api/participant/domains`, registration form domain dropdown | `Requires database migration`, `Requires teammate approval`, `Requires code changes` |
| `profiles.accepted_terms` & `profiles.accepted_at` | `POST /api/auth/acceptance`, login gate to Brochure & Rules | `Requires database migration`, `Requires teammate approval`, `Requires code changes` |
| `projects.objectives` | Registration form project objectives field | `Requires database migration`, `Requires teammate approval`, `Requires code changes` |
| `teams.registration_code` | Human-readable team code (`REG-2026-XXXX`) | `Requires teammate approval`, `Requires database migration` (optional if UUID `team_id` suffices) |
| `rankings.{final_rank, manual_adjustment_reason, submitted_to_admin, submission_note, updated_at}` + `ranking_audit_history` | Manual rank adjustments, submit-to-admin gate, ranking audit history | `Requires database migration`, `Requires teammate approval`, `Requires code changes` |
| `project_submissions.{source_video_url, copied_file_id, copied_file_url, copy_status, drive_folder_url, drive_folder_id}` | Organizer OAuth copy metadata & optional Drive folder URL | `Requires database migration`, `Requires teammate approval`, `Requires code changes` |
| `team_invitations.expires_at` | Legacy invitation expiry check | `Requires teammate approval` (currently absent; `003` uses `status` + `created_at` + `responded_at` only) |

## 2. Proposed Migration 019 Requirements
Draft saved locally at `migrations/019_backend_compatibility.sql` (**NOT executed**). All statements are additive/idempotent (`IF NOT EXISTS`), preserve `max_team_size = 2`, drop zero tables, and delete zero rows.  
- Classification: `Requires teammate approval`, `Requires database migration`, `Requires live verification`.

## 3. Official 8 Evaluation Criteria (Total = 100 Marks)
Per `BrochureRulesPage.jsx` & migration `008_rubric_and_scores.sql`:
1. Problem Relevance — **10**
2. Agent Architecture and Design — **15**
3. Tool Integration and Action — **15**
4. Testing, Reliability and Responsible AI — **10**
5. Innovation and Originality — **15**
6. Reasoning and Decision-Making — **15**
7. Working Prototype and Demo — **15**
8. Presentation — **5**  
**Total: 100** — `Confirmed` (migration `008` matches brochure verbatim).

## 4. Differences Between Migration 008 and Seed 002
- **Criterion #4 wording typo & order**: Migration `008` inserts `'Tool Integration and Action'` (display_order `3`); `seed/002` inserts `'Tool Integration and Ranking'` (display_order `4`) and reorders criteria `1..8`. (`'Testing, Reliability and Responsible AI'` vs `'&'`).
- **Rubric approval status**: Both insert `rubric_versions` v1 as `'proposed'` instead of `'approved'`.
- Classification: `Confirmed` (discrepancy verified in archive), `Requires teammate approval`, `Requires database migration` (reconcile wording & flip v1 to `'approved'`), `Requires live verification` (check live `evaluation_criteria` rows via `scripts/verify_live_supabase.py`).

## 5. Existing L2 Ranking Requirements vs Migration 018
- Migration `018` computes competition `RANK()` over finalized `L1` evaluations ordered by `(total_score DESC, score_15_marks DESC, score_10_marks DESC, presentation_score DESC)` and replaces the entire hackathon snapshot.
- Missing vs existing frontend/backend workflows: `manual_adjustment_reason`, `final_rank`, `submitted_to_admin`, `submission_note`, and `ranking_audit_history`. Also `generate_l1_rankings()` requires `auth.uid() IS NOT NULL` + `is_admin()` (so calling via bare `service_role` fails; backend adapter `AdminSupabaseAdapter.generate_l1_rankings()` implements the exact same algorithm server-side).
- Classification: `Requires teammate approval`, `Requires database migration`, `Requires code changes`, `Requires live verification`.

## 6. Conflicting or Missing RLS Policies (`011_rls_policies.sql`)
- Duplicate/conflicting `SELECT` policies: `projects_read_access` defined twice (L275 strict vs L508 broad `is_evaluator()`); `project_documents` (L350 + L633) and `project_links` (L398 + L646) each combine a strict assignment-scoped policy with a broad `is_evaluator()` policy using PostgreSQL `OR`.
- Missing policies & grants in migrations for 11 tables (`hackathons`, `evaluators`, `evaluator_assignments`, `rubric_versions`, `evaluation_criteria`, `evaluations`, `evaluation_scores`, `evaluation_comments`, `evaluation_history`, `notifications`, `announcements`) — default-deny for client JWTs, bypassed by `service_role`.
- `ENABLE ROW LEVEL SECURITY` omitted in migration SQL `006`–`009` (confirmed enabled live per teammate inspection; `019` adds idempotent `ENABLE ROW LEVEL SECURITY`).
- Classification: `Confirmed` (in ZIP SQL), `Requires teammate approval`, `Requires database migration`, `Requires live verification`.

## 7. Evaluator Access & Assignment Requirements
- Docs state "one evaluator for all participating teams", while strict least-privilege schema includes `evaluator_assignments`. FastAPI enforces `evaluators` + `evaluator_assignments` scoping in `EvaluatorSupabaseAdapter` (fail-closed `403` if unassigned).
- Classification: `Requires teammate approval` (confirm single-evaluator vs multi-evaluator assignment policy), `Requires live verification`.

## 8. Backend Authentication & Supabase Driver Requirements
- Keep **`supabase-py`** (`SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` backend-only). `Confirmed`.
- Verify live JWT signing mode of `avjezfukuimxmjibcwaw` (`ES256`/`RS256` JWKS vs legacy `HS256` `SUPABASE_JWT_SECRET`). `Requires live verification`.
- `handle_new_auth_user()` leaves `profiles.full_name` `NULL` — `supabaseAuthService.js` now writes `full_name` on signup/first login. `Confirmed` (offline), `Requires live verification`.
- Production secrets (`ENVIRONMENT=production`, `JWT_SECRET_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`). `Requires live verification`.

## 9. Routes Currently Returning HTTP `503` in `AUTH_MODE=supabase`

| Route | Exact Reason | Classification |
|---|---|---|
| `POST /api/auth/acceptance` | No `accepted_terms` / `accepted_at` column in `001`–`018` | `Requires database migration`, `Requires code changes` |
| `GET /api/participant/domains` | No `domains` table in `001`–`018` | `Requires database migration`, `Requires code changes` |
| `POST /api/participant/registration` | Missing `domains`, `objectives`, `registration_code` (still rejects `>2` members with `422`) | `Requires database migration`, `Requires code changes` |
| `POST /api/participant/drive-folder` | No `drive_folder_url` / `drive_folder_id` columns on `project_submissions` | `Requires database migration`, `Requires code changes` |
| `POST /api/participant/teams/{team_id}/members` | Legacy `{name,email,phone}` payload lacks `participants.id` | `Requires code changes`, `Requires teammate approval` |
| `GET /api/evaluator/stage-status` | Legacy response expects `submittedCount`/threshold fields & ranking submission status | `Requires code changes` |
| `GET /api/evaluator/dashboard-summary` | Depends on `stage-status` + `domains` + ranking submission status | `Requires code changes` |
| `GET /api/evaluator/teams/{team_id}/evaluation-detail` | Legacy modal shape expects `domains`, `rankingAudit`, and submission attachment dicts | `Requires database migration`, `Requires code changes` |
| `GET /api/evaluator/ranking-history` | No `ranking_audit_history` table in `001`–`018` | `Requires database migration`, `Requires code changes` |
| `PATCH /api/evaluator/rankings/{team_id}/adjust` | Missing `final_rank` / `manual_adjustment_reason` columns on `rankings` | `Requires database migration`, `Requires code changes` |
| `POST /api/evaluator/rankings/submit` | Missing `submitted_to_admin` / `submission_note` columns on `rankings` | `Requires database migration`, `Requires code changes` |
| `GET /api/evaluator/history` | Legacy response expects `domain`, `rankingStatus`, `finalRank` | `Requires database migration`, `Requires code changes` |
| `GET /api/admin/dashboard` | Legacy `AdminDashboardResponse` requires `domains`, `registration_code`, `manual_adjustment_reason`, `submitted_to_admin` | `Requires database migration`, `Requires code changes` |

## 10. Google Drive Metadata Requirements
- Confirmed present: `project_submissions.video_url`, `project_submissions.video_file_id`, `project_links(link_type='demo')`. `Confirmed`.
- Missing for full organizer OAuth copy & folder metadata: `source_video_url`, `copied_file_id`, `copied_file_url`, `copy_status`, `drive_folder_url`, `drive_folder_id` (covered in `019_backend_compatibility.sql`). `Requires database migration`, `Requires code changes`.
- Verify live OAuth consent screen publishing status (`In Production`) and one real video copy into folder `1w3r-ZfdTZQf0ISTb5YLsL2a3Q5ytxETT`. `Requires live verification`.

## 11. Decisions Requiring Database Owner Confirmation
- Approve additive `migrations/019_backend_compatibility.sql` (and confirm whether optional `registration_code` is wanted). `Requires teammate approval`.
- Confirm canonical rubric criterion #4 wording and approve `rubric_versions` v1 (`proposed` → `approved`). `Requires teammate approval`.
- Confirm single-evaluator vs multi-evaluator assignment scoping and duplicate RLS cleanup on `projects`, `project_documents`, `project_links`. `Requires teammate approval`.
- Confirm whether `team_invitations` needs an `expires_at` column. `Requires teammate approval`.

## 12. Ordered Phase 2 Live Supabase Integration Checklist
1. Configure real `SUPABASE_URL` (`https://avjezfukuimxmjibcwaw.supabase.co`), `SUPABASE_SERVICE_ROLE_KEY`, and `AUTH_MODE=legacy` first in backend `.env` (never commit `.env`). `Requires live verification`.
2. Run read-only `python scripts/verify_live_supabase.py` to verify all 26 live tables, rubric v1 marks/wording, and project ref. `Requires live verification`.
3. Review and apply approved additive `migrations/019_backend_compatibility.sql` in Supabase SQL Editor. `Requires teammate approval`, `Requires database migration`.
4. Wire remaining Supabase-mode repositories/routes for `019` fields and remove corresponding `503` guards; re-run offline pytest suite. `Requires code changes`.
5. Configure `AUTH_MODE=supabase`, `VITE_AUTH_PROVIDER=supabase`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_PUBLISHABLE_KEY` (never service-role key on frontend). `Requires live verification`.
6. Execute isolated staging tests (1–17) using clearly labeled test accounts (`participant`, `evaluator`, `admin`) without overwriting real data; confirm Drive OAuth copy, RBAC isolation, max-team-size `2`, locks, correction approval, ranking tie-breaking, and pagination. `Requires live verification`.
7. Clean up test records, keep RLS enabled on all tables, and deploy after sign-off. `Requires live verification`.
