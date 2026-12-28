-- ============================================================================
-- SA-ZVERSE-AI — Migration 024: Participant Case-Insensitive Usernames
-- Target Supabase Project Ref: avjezfukuimxmjibcwaw
--
-- STATUS: PREPARED FORWARD MIGRATION — NOT EXECUTED.
--
-- Purpose:
--   - Store unique, case-insensitive usernames strictly for participant accounts
--     without modifying `public.profiles`, Evaluators, or Admins.
--   - Supports existing participants safely (no backfill assumed; existing
--     profiles remain untouched and valid).
--   - Enforces case-insensitive uniqueness at the PostgreSQL level
--     ("Shruthi" and "shruthi" collide deterministically).
--   - Prevents public/anon username enumeration (no PUBLIC/anon SELECT grant;
--     service_role resolves username -> user_id -> email server-side only).
--
-- ROLLBACK NOTE (DO NOT EXECUTE WITHOUT BACKUP & APPROVAL):
--   - Dropping `public.participant_usernames` permanently DELETES all
--     participant username registrations and breaks username-based login until
--     restored from backup or re-registered by participants. Existing
--     `auth.users`, `public.profiles`, teams, projects, and evaluations are
--     unaffected, but rollback is NOT zero-impact for participant sign-in.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.participant_usernames (
    user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    username text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT participant_usernames_format_chk
        CHECK (username ~ '^[A-Za-z0-9._-]{3,30}$')
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_participant_usernames_lower
    ON public.participant_usernames (LOWER(username));

ALTER TABLE public.participant_usernames ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.participant_usernames FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE public.participant_usernames TO authenticated;
GRANT ALL ON TABLE public.participant_usernames TO service_role;

DROP POLICY IF EXISTS participant_usernames_own_read ON public.participant_usernames;
CREATE POLICY participant_usernames_own_read
ON public.participant_usernames
FOR SELECT
TO authenticated
USING (auth.uid() = user_id);

DROP POLICY IF EXISTS participant_usernames_admin_read ON public.participant_usernames;
CREATE POLICY participant_usernames_admin_read
ON public.participant_usernames
FOR SELECT
TO authenticated
USING (public.is_admin());

COMMIT;
