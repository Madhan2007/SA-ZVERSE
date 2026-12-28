-- ============================================================================
-- SA-ZVERSE-AI — Migration 021: Harden Project, Document & Link RLS
-- Target Supabase Project Ref: avjezfukuimxmjibcwaw
-- Prerequisite: migrations 001–020 (including 011, 015, 019, 020)
--
-- STATUS: PREPARED FORWARD MIGRATION — NOT EXECUTED ON LIVE SUPABASE.
-- Addresses every finding in migration_011_security_audit.md:
--   1. Removes broad permissive `is_evaluator()` SELECT policies on
--      `project_documents` and `project_links`, and ensures `projects_read_access`
--      uses strict `is_assigned_evaluator(id)` scoping (matching RLS_POLICIES.md).
--   2. Tightens `is_project_editable()` to lock edits after submission OR when
--      an evaluation is finalized OR has a pending correction request.
--   3. Replaces unrestricted `FOR ALL` participant policies on `project_documents`
--      and `project_links` with edit-lock-aware INSERT/UPDATE/DELETE policies.
--   4. Prevents non-admin updates to immutable `projects` identity columns
--      (`id`, `team_id`, `hackathon_id`, `created_at`).
--   5. Adds explicit least-privilege REVOKE ALL / GRANTs on `projects`,
--      `project_documents`, `project_links`, `project_versions`, and role helpers.
--   6. Preserves rubric v1 approval_status ('proposed') and max_team_size = 2.
-- ============================================================================

BEGIN;

-- 1. Enforce strict assigned-evaluator read scoping across all three project tables
--    (removes permissive OR overrides from migration 011 lines 508-521, 633-657).
DROP POLICY IF EXISTS project_documents_read ON public.project_documents;
DROP POLICY IF EXISTS project_links_read ON public.project_links;

DROP POLICY IF EXISTS projects_read_access ON public.projects;
CREATE POLICY projects_read_access
    ON public.projects
    FOR SELECT
    TO authenticated
    USING (
        public.is_team_member(team_id)
        OR public.is_assigned_evaluator(id)
        OR public.is_admin()
    );

DROP POLICY IF EXISTS project_documents_read_access ON public.project_documents;
CREATE POLICY project_documents_read_access
    ON public.project_documents
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND (
                  public.is_team_member(p.team_id)
                  OR public.is_assigned_evaluator(p.id)
                  OR public.is_admin()
              )
        )
    );

DROP POLICY IF EXISTS project_links_read_access ON public.project_links;
CREATE POLICY project_links_read_access
    ON public.project_links
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND (
                  public.is_team_member(p.team_id)
                  OR public.is_assigned_evaluator(p.id)
                  OR public.is_admin()
              )
        )
    );

-- 2. Tighten is_project_editable() to also lock finalized evaluations and pending correction requests.
CREATE OR REPLACE FUNCTION public.is_project_editable(
    target_project_id uuid
)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT NOT EXISTS (
        SELECT 1
        FROM public.project_submissions ps
        WHERE ps.project_id = target_project_id
          AND ps.submission_status IN (
              'submitted',
              'under_review',
              'evaluated'
          )
    )
    AND NOT EXISTS (
        SELECT 1
        FROM public.evaluator_assignments ea
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        LEFT JOIN public.evaluation_correction_requests ecr
            ON ecr.evaluation_id = e.id
           AND ecr.status = 'pending'
        WHERE ea.project_id = target_project_id
          AND (
              e.evaluation_status = 'finalized'
              OR ecr.id IS NOT NULL
          )
    );
$$;

REVOKE ALL ON FUNCTION public.is_project_editable(uuid)
FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.is_project_editable(uuid)
TO authenticated;

-- 3. Replace unrestricted FOR ALL participant policies on project_documents & project_links
--    with edit-lock-aware INSERT/UPDATE/DELETE policies.
DROP POLICY IF EXISTS project_documents_participant_manage ON public.project_documents;
DROP POLICY IF EXISTS project_documents_participant_insert ON public.project_documents;
DROP POLICY IF EXISTS project_documents_participant_update ON public.project_documents;
DROP POLICY IF EXISTS project_documents_participant_delete ON public.project_documents;

CREATE POLICY project_documents_participant_insert
    ON public.project_documents
    FOR INSERT
    TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    );

CREATE POLICY project_documents_participant_update
    ON public.project_documents
    FOR UPDATE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    );

CREATE POLICY project_documents_participant_delete
    ON public.project_documents
    FOR DELETE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    );

DROP POLICY IF EXISTS project_links_participant_manage ON public.project_links;
DROP POLICY IF EXISTS project_links_participant_insert ON public.project_links;
DROP POLICY IF EXISTS project_links_participant_update ON public.project_links;
DROP POLICY IF EXISTS project_links_participant_delete ON public.project_links;

CREATE POLICY project_links_participant_insert
    ON public.project_links
    FOR INSERT
    TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    );

CREATE POLICY project_links_participant_update
    ON public.project_links
    FOR UPDATE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    );

CREATE POLICY project_links_participant_delete
    ON public.project_links
    FOR DELETE
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.projects p
            WHERE p.id = project_id
              AND public.is_team_member(p.team_id)
              AND public.is_project_editable(p.id)
        )
    );

-- 4. Prevent non-admin users from altering immutable project identity columns.
--    (Allows backend service_role where auth.uid() IS NULL and allows admins.)
CREATE OR REPLACE FUNCTION public.prevent_participant_project_relocation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF auth.uid() IS NOT NULL AND NOT public.is_admin() THEN
        IF NEW.id IS DISTINCT FROM OLD.id
           OR NEW.team_id IS DISTINCT FROM OLD.team_id
           OR NEW.hackathon_id IS DISTINCT FROM OLD.hackathon_id
           OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
            RAISE EXCEPTION
                'Only admins can modify project identity fields (id, team_id, hackathon_id, created_at).'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.prevent_participant_project_relocation()
FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS projects_prevent_non_admin_relocation ON public.projects;
CREATE TRIGGER projects_prevent_non_admin_relocation
    BEFORE UPDATE ON public.projects
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_participant_project_relocation();

-- 5. Explicit least-privilege table grants (reset defaults before granting).
REVOKE ALL ON public.projects, public.project_documents, public.project_links, public.project_versions
FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE
ON public.projects, public.project_documents, public.project_links
TO authenticated;

-- project_versions only has SELECT + admin-manage policies in migration 011; keep client JWTs read-only.
GRANT SELECT ON public.project_versions TO authenticated;

-- 6. Harden role helper function execute privileges against anon/PUBLIC.
REVOKE ALL ON FUNCTION public.has_app_role(text) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.is_admin() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.is_evaluator() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.is_participant() FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.has_app_role(text) TO authenticated;
GRANT EXECUTE ON FUNCTION public.is_admin() TO authenticated;
GRANT EXECUTE ON FUNCTION public.is_evaluator() TO authenticated;
GRANT EXECUTE ON FUNCTION public.is_participant() TO authenticated;

COMMIT;
