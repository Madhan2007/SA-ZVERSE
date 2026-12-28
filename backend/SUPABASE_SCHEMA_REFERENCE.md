# SA-ZVERSE-AI — Teammate Supabase Schema Reference (001–018)

**Source:** `SA_ZVERSE_SUPABASE.zip` (read-only archive audit; zero SQL executed, zero secrets stored)  
**Target Supabase Project Ref:** `avjezfukuimxmjibcwaw`  
**Backend Driver Decision:** Keep `supabase-py` (`SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY`). Do not rewrite to SQLAlchemy.

---

## 1. Confirmed 26 Public Tables

| # | Table | Migration | Exact Columns | Constraints / Notes |
|---:|---|---|---|---|
| 1 | `profiles` | 002 | `id`, `full_name`, `account_status`, `created_at`, `updated_at` | `id` PK/FK → `auth.users(id)`; `account_status IN ('active','inactive')`; trigger `handle_new_auth_user()` leaves `full_name` NULL |
| 2 | `user_roles` | 002 | `user_id`, `role`, `created_at` | `user_id` PK/FK → `profiles(id)` (**1 role per user**); `role IN ('participant','evaluator','admin')` |
| 3 | `participants` | 003 | `id`, `profile_id`, `phone`, `created_at`, `updated_at` | `profile_id` UNIQUE FK → `profiles(id)` |
| 4 | `teams` | 003 | `id`, `team_name`, `college_name`, `department`, `created_at`, `updated_at` | `length(trim(team_name)) > 0` |
| 5 | `team_members` | 003 | `team_id`, `participant_id`, `member_role`, `joined_at` | PK `(team_id, participant_id)`; `participant_id` UNIQUE; `member_role IN ('leader','member')`; partial UNIQUE `team_members_one_leader`; **max 2 trigger (`004`) locks `teams FOR UPDATE`** |
| 6 | `team_invitations` | 003 | `id`, `team_id`, `participant_id`, `status`, `created_at`, `responded_at` | `status IN ('pending','accepted','declined','cancelled')`; partial UNIQUE `team_invitations_one_pending`; **no `expires_at` column** |
| 7 | `participant_registrations` | 003 | `id`, `participant_id`, `status`, `registered_at`, `updated_at` | `participant_id` UNIQUE FK; `status IN ('pending','confirmed','cancelled')` |
| 8 | `hackathons` | 005 | `id`, `hackathon_name`, `description`, `registration_start`, `registration_end`, `event_start`, `event_end`, `max_team_size`, `status`, `created_at`, `updated_at` | `max_team_size = 2`; `status IN ('draft','registration_open','registration_closed','in_progress','completed')` |
| 9 | `projects` | 006 | `id`, `team_id`, `hackathon_id`, `project_title`, `description`, `problem_statement`, `solution`, `tech_stack`, `ai_tools`, `created_at`, `updated_at` | `UNIQUE(team_id, hackathon_id)`; `tech_stack text[]`, `ai_tools text[]` |
| 10 | `project_submissions` | 006 | `id`, `project_id`, `video_url`, `video_file_id`, `submission_status`, `submitted_at`, `created_at`, `updated_at` | `project_id` UNIQUE FK; `submission_status IN ('draft','submitted','under_review','evaluated')` |
| 11 | `project_documents` | 006 | `id`, `project_id`, `document_type`, `document_url`, `created_at` | `document_type IN ('abstract','ppt','report','other')` |
| 12 | `project_links` | 006 | `id`, `project_id`, `link_type`, `link_url`, `created_at` | `link_type IN ('github','demo','website','other')` |
| 13 | `project_versions` | 006 | `id`, `submission_id`, `version_number`, `video_url`, `snapshot`, `created_at` | `UNIQUE(submission_id, version_number)`; `version_number > 0`; `snapshot jsonb` |
| 14 | `evaluators` | 007 | `id`, `profile_id`, `designation`, `organization`, `created_at`, `updated_at` | `profile_id` UNIQUE FK → `profiles(id)` |
| 15 | `evaluator_assignments` | 007 | `id`, `evaluator_id`, `project_id`, `evaluation_level`, `assignment_status`, `assigned_at`, `completed_at` | `evaluation_level IN ('L1','L2')`; `assignment_status IN ('assigned','in_progress','completed')`; `UNIQUE(evaluator_id, project_id, evaluation_level)` |
| 16 | `rubric_versions` | 008 | `id`, `version_number`, `rubric_name`, `approval_status`, `created_at` | `version_number > 0` UNIQUE; `approval_status IN ('proposed','approved','retired')` |
| 17 | `evaluation_criteria` | 008 | `id`, `rubric_version_id`, `criterion_name`, `description`, `max_marks`, `display_order` | `UNIQUE(rubric_version_id, display_order)`; `UNIQUE(id, rubric_version_id, max_marks)` |
| 18 | `evaluations` | 008 | `id`, `assignment_id`, `rubric_version_id`, `evaluation_status`, `total_score`, `finalized_at`, `created_at`, `updated_at` | `assignment_id` UNIQUE FK; `evaluation_status IN ('draft','finalized')`; `UNIQUE(id, rubric_version_id)` |
| 19 | `evaluation_scores` | 008 | `id`, `evaluation_id`, `rubric_version_id`, `criterion_id`, `max_marks`, `score`, `created_at` | Composite FKs enforce rubric + max_marks; `score BETWEEN 0 AND max_marks`; `UNIQUE(evaluation_id, criterion_id)` |
| 20 | `evaluation_comments` | 008 | `id`, `evaluation_id`, `comment_text`, `created_at` | FK → `evaluations(id)` |
| 21 | `evaluation_history` | 008 | `id`, `evaluation_id`, `action`, `previous_data`, `new_data`, `created_at` | `previous_data`/`new_data` `jsonb` |
| 22 | `notifications` | 009 | `id`, `user_id`, `title`, `message`, `notification_type`, `related_entity_type`, `related_entity_id`, `is_read`, `read_at`, `created_at` | `notification_type IN ('general','submission','evaluation','ranking','system')`; `read_at` coupled to `is_read` |
| 23 | `announcements` | 009 | `id`, `title`, `message`, `target_audience`, `announcement_status`, `created_by`, `published_at`, `created_at`, `updated_at` | `target_audience IN ('all','participants','evaluators','admins')`; `announcement_status IN ('draft','published','archived')` |
| 24 | `evaluation_correction_requests` | 015 | `id`, `evaluation_id`, `requested_by`, `reason`, `status`, `reviewed_by`, `review_notes`, `created_at`, `reviewed_at` | `status IN ('pending','approved','rejected')`; partial UNIQUE `idx_correction_one_pending`; review fields coupled to status |
| 25 | `evaluation_correction_history` | 016 | `id`, `correction_request_id`, `evaluation_id`, `action`, `performed_by`, `previous_data`, `new_data`, `created_at` | `action IN ('requested','approved','rejected','reopened','refinalized')`; trigger `017` logs `requested`/`approved`/`rejected` only |
| 26 | `rankings` | 018 | `id`, `hackathon_id`, `project_id`, `evaluation_id`, `rank_position`, `total_score`, `score_15_marks`, `score_10_marks`, `presentation_score`, `created_at` | `project_id` UNIQUE; `evaluation_id` UNIQUE; `rank_position > 0`; `total_score BETWEEN 0 AND 100` |

## 2. Missing Fields / Teammate Decisions Still Pending
1. `domains` table or domain column (registration domain selection).
2. `accepted_terms` / `accepted_at` columns (brochure & rules acceptance persistence).
3. `projects.objectives` and `teams.registration_code` (optional; UUID `team_id` works as ID).
4. `rankings` manual adjustment (`manual_adjustment_reason`, `submitted_to_admin`, `submission_note`, `final_rank`).
5. `project_submissions` / `project_links` convention for Google Drive folder URL & organizer OAuth copy metadata.
6. Rubric criterion #4 reconciliation (`008`: `'Tool Integration and Action'` vs `seed/002`: `'Tool Integration and Ranking'`) and approving `rubric_versions` v1 (`'proposed'` → `'approved'`).
7. `011_rls_policies.sql` cleanup: drop duplicate broad `is_evaluator()` `SELECT` policies on `projects`, `project_documents`, and `project_links`, and add explicit RLS policies/grants for the 11 policy-less tables.
8. Optional hardening: `set_updated_at` triggers on `projects`, `project_submissions`, `evaluators`, `announcements`; `SET search_path = ''` on `check_team_size()`.
