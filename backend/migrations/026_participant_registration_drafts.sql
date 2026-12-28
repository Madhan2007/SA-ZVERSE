-- ============================================================================
-- SA-ZVERSE-AI — Migration 026: Participant Pre-Registration Draft Persistence
-- Target Supabase Project Ref: avjezfukuimxmjibcwaw
-- Prerequisite: auth.users, public.is_admin() (migrations 001–025)
--
-- STATUS: PREPARED FORWARD MIGRATION — NOT EXECUTED.
--
-- Purpose:
--   - Persist participant pre-registration team/project draft form data
--     across browser refreshes, logouts, and devices WITHOUT auto-submitting
--     or creating incomplete teams/projects/registrations.
--   - Strictly scoped per authenticated user (`user_id = auth.uid()`).
--   - Completely additive and idempotent; touches zero existing tables/rows.
--
-- ROLLBACK NOTE (DO NOT EXECUTE WITHOUT BACKUP & APPROVAL):
--   - Dropping `public.participant_registration_drafts` permanently deletes
--     all unsaved pre-registration drafts. Submitted teams, projects, and
--     evaluations are completely unaffected.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.participant_registration_drafts (
    user_id    uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    payload    jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.participant_registration_drafts ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.participant_registration_drafts FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.participant_registration_drafts TO authenticated;
GRANT ALL ON TABLE public.participant_registration_drafts TO service_role;

DROP POLICY IF EXISTS participant_drafts_own_select ON public.participant_registration_drafts;
CREATE POLICY participant_drafts_own_select
    ON public.participant_registration_drafts
    FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id);

DROP POLICY IF EXISTS participant_drafts_own_insert ON public.participant_registration_drafts;
CREATE POLICY participant_drafts_own_insert
    ON public.participant_registration_drafts
    FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS participant_drafts_own_update ON public.participant_registration_drafts;
CREATE POLICY participant_drafts_own_update
    ON public.participant_registration_drafts
    FOR UPDATE
    TO authenticated
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS participant_drafts_own_delete ON public.participant_registration_drafts;
CREATE POLICY participant_drafts_own_delete
    ON public.participant_registration_drafts
    FOR DELETE
    TO authenticated
    USING (auth.uid() = user_id);

DROP POLICY IF EXISTS participant_drafts_admin_read ON public.participant_registration_drafts;
CREATE POLICY participant_drafts_admin_read
    ON public.participant_registration_drafts
    FOR SELECT
    TO authenticated
    USING (public.is_admin());

COMMIT;
