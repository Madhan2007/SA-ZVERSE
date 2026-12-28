-- ============================================================================
-- DRAFT — DO NOT EXECUTE ON LIVE SUPABASE WITHOUT TEAMMATE APPROVAL
-- Target Project Ref: avjezfukuimxmjibcwaw
--
-- Purpose:
-- Enforce the strict SA-ZVERSE-AI maximum team size of 2 participants
-- (1 leader, or 1 leader + 1 member) atomically at the PostgreSQL layer so
-- simultaneous registrations, joins, or invitation acceptances across multiple
-- FastAPI workers or direct Supabase clients can NEVER exceed 2 members.
--
-- Why an in-process Python lock alone is NOT enough:
-- Python locks serialize requests inside one worker process only. PostgreSQL
-- row-level locking (`FOR UPDATE` on `public.teams`) guarantees strict
-- serialization across ALL workers, instances, and direct PostgREST calls.
--
-- Prerequisite:
-- Run read-only `app/repositories/schema_inspector_queries.sql` first to
-- confirm exact columns/constraints on `public.team_members`,
-- `public.team_invitations`, and `public.participants`.
-- ============================================================================

-- 1. Hard limit trigger on confirmed `public.team_members` table
--    (confirmed columns: team_id, participant_id, member_role, joined_at).
--    On the teammate's schema, `public.teams` has NO `leader_id` column, so
--    both the leader AND the second member are rows in `public.team_members`.
CREATE OR REPLACE FUNCTION public.enforce_max_team_size_2()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
DECLARE
    current_count integer;
BEGIN
    -- Lock the parent team row to serialize concurrent inserts/updates.
    PERFORM 1
    FROM public.teams
    WHERE id = NEW.team_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Team % does not exist.', NEW.team_id
            USING ERRCODE = 'foreign_key_violation';
    END IF;

    -- Prevent duplicate participant rows in the same team.
    IF EXISTS (
        SELECT 1
        FROM public.team_members tm
        WHERE tm.team_id = NEW.team_id
          AND tm.participant_id = NEW.participant_id
          AND (TG_OP = 'INSERT' OR tm.team_id IS DISTINCT FROM OLD.team_id OR tm.participant_id IS DISTINCT FROM OLD.participant_id)
    ) THEN
        RAISE EXCEPTION 'Participant % is already a member of team %.', NEW.participant_id, NEW.team_id
            USING ERRCODE = 'unique_violation';
    END IF;

    -- Count existing members AFTER acquiring the team row lock.
    SELECT COUNT(*) INTO current_count
    FROM public.team_members tm
    WHERE tm.team_id = NEW.team_id
      AND NOT (
          TG_OP = 'UPDATE'
          AND tm.team_id = OLD.team_id
          AND tm.participant_id = OLD.participant_id
      );

    IF current_count >= 2 THEN
        RAISE EXCEPTION 'Maximum team size is 2 participants (1 leader + 1 member).'
            USING ERRCODE = 'check_violation';
    END IF;

    RETURN NEW;
END;
$$;

-- DROP TRIGGER IF EXISTS trg_enforce_max_team_size_2 ON public.team_members;
-- CREATE TRIGGER trg_enforce_max_team_size_2
--     BEFORE INSERT OR UPDATE OF team_id, participant_id
--     ON public.team_members
--     FOR EACH ROW
--     EXECUTE FUNCTION public.enforce_max_team_size_2();

-- 2. Recommended unique constraint (confirm whether already present via query #2):
-- ALTER TABLE public.team_members
--     ADD CONSTRAINT uq_team_members_team_participant UNIQUE (team_id, participant_id);

-- 3. DRAFT atomic invitation-acceptance RPC (PLACEHOLDER column names below —
--    replace `<...>` ONLY after `schema_inspector_queries.sql` confirms
--    `public.team_invitations` and `public.participants`!).
/*
CREATE OR REPLACE FUNCTION public.accept_team_invitation_atomic(
    p_invitation_id uuid,
    p_auth_user_id  uuid
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_inv            record;
    v_participant_id uuid;
    v_count          integer;
BEGIN
    SELECT * INTO v_inv
    FROM public.team_invitations
    WHERE id = p_invitation_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Invitation not found.' USING ERRCODE = 'no_data_found';
    END IF;

    -- Lock the target team BEFORE checking current member count.
    PERFORM 1 FROM public.teams WHERE id = v_inv.<team_id_col> FOR UPDATE;

    IF v_inv.<status_col> <> 'pending' THEN
        RAISE EXCEPTION 'Invitation is no longer pending.' USING ERRCODE = 'check_violation';
    END IF;

    -- Resolve authenticated participant record & verify recipient match.
    SELECT id INTO v_participant_id
    FROM public.participants
    WHERE <auth_user_id_col> = p_auth_user_id;

    IF v_participant_id IS NULL OR v_inv.<invited_participant_col> <> v_participant_id THEN
        RAISE EXCEPTION 'Not authorized to accept this invitation.' USING ERRCODE = 'insufficient_privilege';
    END IF;

    SELECT COUNT(*) INTO v_count
    FROM public.team_members
    WHERE team_id = v_inv.<team_id_col>;

    IF v_count >= 2 THEN
        RAISE EXCEPTION 'Maximum team size is 2 participants (1 leader + 1 member).'
            USING ERRCODE = 'check_violation';
    END IF;

    INSERT INTO public.team_members (team_id, participant_id, member_role)
    VALUES (v_inv.<team_id_col>, v_participant_id, '<confirmed_member_role_value>');

    UPDATE public.team_invitations
    SET <status_col> = 'accepted',
        <responded_at_col> = now()
    WHERE id = p_invitation_id;

    RETURN jsonb_build_object(
        'team_id', v_inv.<team_id_col>,
        'participant_id', v_participant_id,
        'status', 'accepted'
    );
END;
$$;
*/
