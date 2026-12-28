-- ============================================================================
-- SA-ZVERSE-AI — Migration 019: Backend Compatibility (ADDITIVE / NON-DESTRUCTIVE)
-- Target Supabase Project Ref: avjezfukuimxmjibcwaw
--
-- STATUS: UPDATED PER FINAL SAFETY AUDIT — NOT EXECUTED YET.
-- Safe properties:
--   - Uses IF NOT EXISTS everywhere; drops ZERO tables and deletes ZERO rows.
--   - Preserves all 26 tables, constraints, and max_team_size = 2 trigger (004).
--   - Does NOT approve rubric v1 (remains 'proposed' pending organizer approval).
--   - Keeps RLS enabled on all tables and enforces explicit REVOKE ALL before GRANT.
--   - Protects manual ranking adjustments / submitted rankings from silent DELETE.
-- ============================================================================

BEGIN;

-- 1. Domains table (required by GET /api/participant/domains and registration form)
CREATE TABLE IF NOT EXISTS public.domains (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL UNIQUE,
    description text NOT NULL DEFAULT '',
    is_active   boolean NOT NULL DEFAULT true,
    created_at  timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.domains ENABLE ROW LEVEL SECURITY;

-- Explicit least-privilege reset before granting read access (matches migrations 002/015/016/018)
REVOKE ALL ON public.domains FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.domains TO anon, authenticated;

-- Clean up old combined policy name if an earlier draft was ever applied
DROP POLICY IF EXISTS domains_read_authenticated ON public.domains;

-- Public read of active domains only (never invokes public.is_admin() for anon)
DROP POLICY IF EXISTS domains_read_public ON public.domains;
CREATE POLICY domains_read_public
    ON public.domains
    FOR SELECT
    TO anon, authenticated
    USING (is_active = true);

-- Admin-only read of all domains (including inactive)
DROP POLICY IF EXISTS domains_admin_read ON public.domains;
CREATE POLICY domains_admin_read
    ON public.domains
    FOR SELECT
    TO authenticated
    USING (public.is_admin());

-- Admin-only management policy (FastAPI service_role bypasses RLS; client JWT writes
-- additionally require explicit admin GRANTs if ever enabled in the future)
DROP POLICY IF EXISTS domains_admin_manage ON public.domains;
CREATE POLICY domains_admin_manage
    ON public.domains
    FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

-- Seed the 12 official brochure domains (matching BrochureRulesPage.jsx)
INSERT INTO public.domains (name, description) VALUES
    ('Healthcare & Life Sciences', 'Clinical triage, diagnostics, and medical AI agents.'),
    ('Education & Future Learning', 'Adaptive tutoring and learning assistant agents.'),
    ('Agriculture & Food Technology', 'Precision farming, crop advisory, and supply agents.'),
    ('Smart Campus & Smart Cities', 'Campus/urban intelligence, utilities, and civic routing.'),
    ('Industry, Manufacturing & Robotics', 'Automation, predictive maintenance, and robotics.'),
    ('Finance, Business & Entrepreneurship', 'FinTech, fraud triage, and business workflow agents.'),
    ('Cybersecurity & Digital Safety', 'Threat detection, compliance, and digital safety AI.'),
    ('Environment, Climate & Sustainability', 'Climate intelligence, conservation, and sustainability.'),
    ('Transportation, Mobility & Logistics', 'Routing, fleet intelligence, and logistics agents.'),
    ('Social Impact, Accessibility & Inclusion', 'Assistive and inclusive public-service AI interfaces.'),
    ('Research, Science & Innovation', 'Scientific discovery, RAG, and research assistants.'),
    ('Open Innovation (Real-world Problems)', 'Cross-domain real-world AI agent challenges.')
ON CONFLICT (name) DO NOTHING;

-- 2. Terms & Brochure acceptance on public.profiles
--    (Migration 002 grants client JWT UPDATE on full_name only, so accepted_terms
--    cannot be self-spoofed by participants and is updated only via backend/admin.)
ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS accepted_terms boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS accepted_at timestamptz;

-- 3. Optional team registration code (keeps UUID primary key intact)
ALTER TABLE public.teams
    ADD COLUMN IF NOT EXISTS registration_code text UNIQUE;

-- 4. Project domain FK and objectives
ALTER TABLE public.projects
    ADD COLUMN IF NOT EXISTS domain_id uuid REFERENCES public.domains(id) ON DELETE RESTRICT,
    ADD COLUMN IF NOT EXISTS objectives text NOT NULL DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_projects_domain_id ON public.projects (domain_id);

-- 5. Google Drive video copy & optional folder metadata on public.project_submissions
--    (Existing columns video_url and video_file_id from migration 006 are preserved.)
ALTER TABLE public.project_submissions
    ADD COLUMN IF NOT EXISTS source_video_url text,
    ADD COLUMN IF NOT EXISTS copied_file_id text,
    ADD COLUMN IF NOT EXISTS copied_file_url text,
    ADD COLUMN IF NOT EXISTS copied_file_name text,
    ADD COLUMN IF NOT EXISTS copied_at timestamptz,
    ADD COLUMN IF NOT EXISTS copy_status text NOT NULL DEFAULT 'none'
        CHECK (copy_status IN ('none', 'submitted', 'copied', 'failed')),
    ADD COLUMN IF NOT EXISTS drive_folder_url text,
    ADD COLUMN IF NOT EXISTS drive_folder_id text,
    ADD COLUMN IF NOT EXISTS drive_folder_name text,
    ADD COLUMN IF NOT EXISTS drive_folder_checklist jsonb,
    ADD COLUMN IF NOT EXISTS drive_folder_verified_at timestamptz;

CREATE INDEX IF NOT EXISTS idx_project_submissions_video_file_id
    ON public.project_submissions (video_file_id);
CREATE INDEX IF NOT EXISTS idx_project_submissions_copied_file_id
    ON public.project_submissions (copied_file_id);

-- 6. Ranking manual adjustments & submission-to-admin workflow on public.rankings
ALTER TABLE public.rankings
    ADD COLUMN IF NOT EXISTS final_rank integer CHECK (final_rank >= 1),
    ADD COLUMN IF NOT EXISTS manual_adjustment_reason text,
    ADD COLUMN IF NOT EXISTS submitted_to_admin boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS submission_note text,
    ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS public.ranking_audit_history (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    ranking_id    uuid REFERENCES public.rankings(id) ON DELETE SET NULL,
    project_id    uuid NOT NULL REFERENCES public.projects(id) ON DELETE RESTRICT,
    action        text NOT NULL CHECK (action IN ('generated', 'manual_adjustment', 'submitted_to_admin')),
    actor_id      uuid REFERENCES public.profiles(id) ON DELETE SET NULL,
    previous_rank integer CHECK (previous_rank IS NULL OR previous_rank >= 1),
    new_rank      integer CHECK (new_rank IS NULL OR new_rank >= 1),
    reason        text,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ranking_audit_project_created
    ON public.ranking_audit_history (project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ranking_audit_ranking_id
    ON public.ranking_audit_history (ranking_id);

ALTER TABLE public.ranking_audit_history ENABLE ROW LEVEL SECURITY;

-- Explicit least-privilege reset before granting read access
REVOKE ALL ON public.ranking_audit_history FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.ranking_audit_history TO authenticated;

-- Admin-only SELECT (least-privilege, matching migration 016 evaluation_correction_history).
-- FastAPI serves sanitized, assignment-scoped ranking history to evaluators via service_role.
DROP POLICY IF EXISTS ranking_audit_admin_evaluator_read ON public.ranking_audit_history;
DROP POLICY IF EXISTS ranking_audit_admin_read ON public.ranking_audit_history;
CREATE POLICY ranking_audit_admin_read
    ON public.ranking_audit_history
    FOR SELECT
    TO authenticated
    USING (public.is_admin());

-- 7. Protect adjusted or submitted rankings from silent DELETE (e.g. migration 018 regeneration)
--    Normal DELETE of unadjusted, unsubmitted ranking rows continues to work.
CREATE OR REPLACE FUNCTION public.prevent_protected_ranking_delete()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF OLD.final_rank IS NOT NULL
       OR OLD.manual_adjustment_reason IS NOT NULL
       OR OLD.submitted_to_admin = true THEN
        RAISE EXCEPTION
            'Cannot delete ranking % (project %): manual adjustment or admin submission exists. Use upsert-based regeneration to preserve ranking history.',
            OLD.id,
            OLD.project_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
END;
$$;

DROP TRIGGER IF EXISTS rankings_protect_manual_and_submitted ON public.rankings;
CREATE TRIGGER rankings_protect_manual_and_submitted
    BEFORE DELETE ON public.rankings
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_protected_ranking_delete();

-- 8. Ensure missing updated_at triggers are attached (idempotent, transactional)
DROP TRIGGER IF EXISTS projects_set_updated_at ON public.projects;
CREATE TRIGGER projects_set_updated_at
    BEFORE UPDATE ON public.projects
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS project_submissions_set_updated_at ON public.project_submissions;
CREATE TRIGGER project_submissions_set_updated_at
    BEFORE UPDATE ON public.project_submissions
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS evaluators_set_updated_at ON public.evaluators;
CREATE TRIGGER evaluators_set_updated_at
    BEFORE UPDATE ON public.evaluators
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS announcements_set_updated_at ON public.announcements;
CREATE TRIGGER announcements_set_updated_at
    BEFORE UPDATE ON public.announcements
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS rankings_set_updated_at ON public.rankings;
CREATE TRIGGER rankings_set_updated_at
    BEFORE UPDATE ON public.rankings
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- 9. Ensure RLS is enabled on all 006-009 tables (idempotent, matches live inspection)
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluators ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluator_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rubric_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_criteria ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_scores ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_comments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.announcements ENABLE ROW LEVEL SECURITY;

-- ----------------------------------------------------------------------------
-- Notes / Deliberately Deferred Items (NOT executed here):
--
-- A. Rubric v1 criterion #4:
--    Redundant UPDATE removed because live verification on avjezfukuimxmjibcwaw
--    confirmed `has_seed002_typo = False`. Rubric v1 stays `approval_status = 'proposed'`
--    pending explicit organizer approval.
--
-- B. `project_documents.document_type` ('abstract','ppt','report','other'):
--    Existing CHECK constraint is NOT dropped blindly without confirming its exact
--    pg_constraint name. Map architecture diagrams to 'other' in backend code OR
--    expand the CHECK constraint in a follow-up migration after inspecting conname.
--
-- C. Safe ranking regeneration strategy (implemented in forward migration 020_safe_ranking_regeneration.sql):
--    Replaces migration 018's DELETE+INSERT RPC with INSERT ... ON CONFLICT (project_id) DO UPDATE
--    to update ONLY computed fields (`evaluation_id`, `rank_position`, `total_score`,
--    `score_15_marks`, `score_10_marks`, `presentation_score`), preserving `id` (keeps
--    `ranking_audit_history.ranking_id` intact), `final_rank`, `manual_adjustment_reason`,
--    `submitted_to_admin`, and `submission_note`, and logging `'generated'` audit entries
--    whenever rank_position, total_score, score_15_marks, score_10_marks, presentation_score,
--    or evaluation_id changes. Fails closed if submitted_to_admin = true, if a manually
--    adjusted row no longer has a finalized L1 evaluation, or if multiple finalized L1
--    evaluations exist for the same project.
--
-- D. Duplicate broad is_evaluator() SELECT policies in migration 011:
--    Review with database owner before dropping `project_documents_read` /
--    `project_links_read` if switching from single-evaluator to multi-evaluator scoping.
-- ----------------------------------------------------------------------------

COMMIT;
