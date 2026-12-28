-- ============================================================================
-- SA-ZVERSE-AI — Migration 025: Admin Ranking Review, Publication & Safeguards
-- Target Supabase Project Ref: avjezfukuimxmjibcwaw
-- Prerequisite: migrations 001–024 (strictly after 022 & 023)
--
-- STATUS: PREPARED FORWARD MIGRATION — NOT EXECUTED.
--
-- Safe & security properties:
--   - Additive only: preserves all existing ranking records, IDs, scores,
--     manual adjustments, submitted_to_admin flags, and audit history.
--   - Database-level BEFORE UPDATE trigger blocks non-admin client JWTs from
--     modifying review/publication fields even if an UPDATE grant is added later.
--   - Database-level trigger makes `published` ranking rows immutable.
--   - Updates `public.generate_l1_rankings(uuid)` to preserve Migration 023's
--     deterministic ROW_NUMBER() tie-breaking AND block regeneration once any
--     row is `approved` or `published` (prevents bypassing Admin review).
--   - Adds three atomic SECURITY DEFINER RPCs (SET search_path = '') using
--     FOR UPDATE serialization + explicit `public.is_admin()` checks:
--       * public.approve_hackathon_rankings(uuid, text)
--       * public.reject_hackathon_rankings(uuid, text)
--       * public.publish_hackathon_rankings(uuid, text)
--   - Idempotent (`IF NOT EXISTS`, `CREATE OR REPLACE`, `DROP TRIGGER IF EXISTS`).
--
-- ROLLBACK NOTE (DO NOT EXECUTE WITHOUT BACKUP & APPROVAL):
--   - Dropping the added columns, functions, or narrowing the CHECK constraint
--     after approval/rejection/publication records exist will PERMANENTLY DELETE
--     admin review statuses, reviewer IDs, notes, timestamps, and publication
--     audit entries. Rolling back `generate_l1_rankings(uuid)` removes the
--     approved/published regeneration lock.
-- ============================================================================

BEGIN;

-- 1. Additive admin review & publication columns on public.rankings
ALTER TABLE public.rankings
    ADD COLUMN IF NOT EXISTS admin_review_status text NOT NULL DEFAULT 'pending'
        CHECK (admin_review_status IN ('pending', 'approved', 'rejected', 'published')),
    ADD COLUMN IF NOT EXISTS admin_reviewed_by uuid REFERENCES public.profiles(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS admin_review_note text,
    ADD COLUMN IF NOT EXISTS admin_reviewed_at timestamptz,
    ADD COLUMN IF NOT EXISTS published_at timestamptz,
    ADD COLUMN IF NOT EXISTS published_by uuid REFERENCES public.profiles(id) ON DELETE SET NULL;

-- 2. Expand ranking_audit_history.action CHECK constraint safely
DO $$
DECLARE
    constraint_name text;
BEGIN
    SELECT c.conname INTO constraint_name
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'public'
      AND t.relname = 'ranking_audit_history'
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) ILIKE '%action%'
    LIMIT 1;

    IF constraint_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.ranking_audit_history DROP CONSTRAINT %I', constraint_name);
    END IF;

    ALTER TABLE public.ranking_audit_history
        ADD CONSTRAINT ranking_audit_history_action_check
        CHECK (action IN (
            'generated',
            'manual_adjustment',
            'submitted_to_admin',
            'approved',
            'rejected',
            'published'
        ));
END $$;

-- 3. Explicit least-privilege table grants (do not rely on absent grants alone)
REVOKE ALL ON TABLE public.rankings FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE public.ranking_audit_history FROM PUBLIC, anon, authenticated;
GRANT SELECT ON TABLE public.rankings TO authenticated;
GRANT SELECT ON TABLE public.ranking_audit_history TO authenticated;
GRANT ALL ON TABLE public.rankings TO service_role;
GRANT ALL ON TABLE public.ranking_audit_history TO service_role;

-- 4. Database-level trigger protecting review/publication fields & published immutability
CREATE OR REPLACE FUNCTION public.protect_ranking_admin_fields()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    -- Published rankings are strictly immutable once published.
    IF OLD.admin_review_status = 'published' THEN
        RAISE EXCEPTION
            'Cannot modify ranking %: published rankings are immutable.',
            OLD.id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Non-admin authenticated JWTs can NEVER modify admin review/publication fields.
    IF auth.uid() IS NOT NULL AND NOT public.is_admin() THEN
        IF NEW.admin_review_status IS DISTINCT FROM OLD.admin_review_status
           OR NEW.admin_reviewed_by IS DISTINCT FROM OLD.admin_reviewed_by
           OR NEW.admin_review_note IS DISTINCT FROM OLD.admin_review_note
           OR NEW.admin_reviewed_at IS DISTINCT FROM OLD.admin_reviewed_at
           OR NEW.published_at IS DISTINCT FROM OLD.published_at
           OR NEW.published_by IS DISTINCT FROM OLD.published_by THEN
            RAISE EXCEPTION
                'Only administrators can modify ranking review or publication fields.'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.protect_ranking_admin_fields()
FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS rankings_protect_admin_fields ON public.rankings;
CREATE TRIGGER rankings_protect_admin_fields
    BEFORE UPDATE ON public.rankings
    FOR EACH ROW
    EXECUTE FUNCTION public.protect_ranking_admin_fields();

-- 4b. Database-level BEFORE DELETE safeguard for approved & published rankings
--     (complements Migration 019's rankings_protect_manual_and_submitted trigger).
CREATE OR REPLACE FUNCTION public.protect_approved_published_ranking_delete()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF OLD.admin_review_status IN ('approved', 'published') THEN
        RAISE EXCEPTION
            'Cannot delete ranking %: % rankings are protected and cannot be deleted.',
            OLD.id,
            OLD.admin_review_status
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
END;
$$;

REVOKE ALL ON FUNCTION public.protect_approved_published_ranking_delete()
FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS rankings_protect_approved_published_delete ON public.rankings;
CREATE TRIGGER rankings_protect_approved_published_delete
    BEFORE DELETE ON public.rankings
    FOR EACH ROW
    EXECUTE FUNCTION public.protect_approved_published_ranking_delete();

-- 5. Hardened generate_l1_rankings(uuid): preserves Migration 023 deterministic
--    ROW_NUMBER() tie-breaking AND blocks regeneration after approval/publication.
CREATE OR REPLACE FUNCTION public.generate_l1_rankings(
    target_hackathon_id uuid
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required.';
    END IF;

    IF NOT (
        public.is_admin()
        OR (
            public.is_evaluator()
            AND EXISTS (
                SELECT 1
                FROM public.evaluators ev
                JOIN public.evaluator_assignments ea
                    ON ea.evaluator_id = ev.id
                JOIN public.projects p
                    ON p.id = ea.project_id
                WHERE ev.profile_id = auth.uid()
                  AND p.hackathon_id = target_hackathon_id
            )
        )
    ) THEN
        RAISE EXCEPTION 'Only admins or evaluators assigned to this hackathon can generate rankings.';
    END IF;

    -- Serialize ranking generation for this hackathon.
    PERFORM 1
    FROM public.hackathons
    WHERE id = target_hackathon_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Hackathon not found.';
    END IF;

    -- Lock existing ranking rows for deterministic snapshot comparison and updates.
    PERFORM 1
    FROM public.rankings
    WHERE hackathon_id = target_hackathon_id
    FOR UPDATE;

    -- Block regeneration once any ranking row has been submitted, approved, or published.
    IF EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND (
              r.submitted_to_admin = true
              OR r.admin_review_status IN ('approved', 'published')
          )
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: rankings are submitted, approved, or published.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if more than one finalized L1 evaluation exists for the same project.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        JOIN public.evaluation_scores es
            ON es.evaluation_id = e.id
        JOIN public.evaluation_criteria ec
            ON ec.id = es.criterion_id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
        GROUP BY p.id
        HAVING COUNT(DISTINCT e.id) > 1
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: one or more projects have multiple finalized L1 evaluations. Current SA-ZVERSE-AI rules allow one L1 evaluation per project.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Refuse regeneration if a manually adjusted ranking row no longer has a finalized L1 evaluation.
    IF EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND (
              r.final_rank IS NOT NULL
              OR r.manual_adjustment_reason IS NOT NULL
          )
          AND NOT EXISTS (
              SELECT 1
              FROM public.projects p
              JOIN public.evaluator_assignments ea
                  ON ea.project_id = p.id
              JOIN public.evaluations e
                  ON e.assignment_id = ea.id
              JOIN public.evaluation_scores es
                  ON es.evaluation_id = e.id
              JOIN public.evaluation_criteria ec
                  ON ec.id = es.criterion_id
              WHERE p.id = r.project_id
                AND p.hackathon_id = target_hackathon_id
                AND ea.evaluation_level = 'L1'
                AND e.evaluation_status = 'finalized'
          )
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: a manually adjusted ranking row no longer has a finalized L1 evaluation. Resolve or refinalize it first.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Remove only stale UNPROTECTED rows whose evaluation is no longer finalized.
    DELETE FROM public.rankings r
    WHERE r.hackathon_id = target_hackathon_id
      AND r.final_rank IS NULL
      AND r.manual_adjustment_reason IS NULL
      AND r.submitted_to_admin = false
      AND r.admin_review_status NOT IN ('approved', 'published')
      AND NOT EXISTS (
          SELECT 1
          FROM public.projects p
          JOIN public.evaluator_assignments ea
              ON ea.project_id = p.id
          JOIN public.evaluations e
              ON e.assignment_id = ea.id
          JOIN public.evaluation_scores es
              ON es.evaluation_id = e.id
          JOIN public.evaluation_criteria ec
              ON ec.id = es.criterion_id
          WHERE p.id = r.project_id
            AND p.hackathon_id = target_hackathon_id
            AND ea.evaluation_level = 'L1'
            AND e.evaluation_status = 'finalized'
      );

    WITH prev_rankings AS (
        SELECT
            r.id,
            r.project_id,
            r.evaluation_id,
            r.rank_position,
            r.total_score,
            r.score_15_marks,
            r.score_10_marks,
            r.presentation_score
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
    ),
    scored_projects AS (
        SELECT
            p.id AS project_id,
            p.team_id AS team_id,
            e.id AS evaluation_id,
            ps.submitted_at AS submitted_at,
            SUM(es.score) AS total_score,
            COALESCE(SUM(es.score)
                FILTER (WHERE ec.criterion_name = 'Tool Integration and Action'), 0)
                AS tool_integration_score,
            COALESCE(SUM(es.score)
                FILTER (WHERE ec.criterion_name = 'Reasoning and Decision-Making'), 0)
                AS reasoning_score,
            COALESCE(SUM(es.score)
                FILTER (WHERE es.max_marks = 15), 0)
                AS score_15_marks,
            COALESCE(SUM(es.score)
                FILTER (WHERE es.max_marks = 10), 0)
                AS score_10_marks,
            COALESCE(SUM(es.score)
                FILTER (WHERE ec.criterion_name = 'Presentation'), 0)
                AS presentation_score
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        JOIN public.evaluation_scores es
            ON es.evaluation_id = e.id
        JOIN public.evaluation_criteria ec
            ON ec.id = es.criterion_id
        LEFT JOIN (
            SELECT
                project_id,
                MIN(submitted_at) AS submitted_at
            FROM public.project_submissions
            WHERE submitted_at IS NOT NULL
              AND submission_status IN ('submitted', 'under_review', 'evaluated')
            GROUP BY project_id
        ) ps ON ps.project_id = p.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
        GROUP BY p.id, p.team_id, e.id, ps.submitted_at
    ),
    ranked_projects AS (
        SELECT
            sp.project_id,
            sp.evaluation_id,
            sp.total_score,
            sp.score_15_marks,
            sp.score_10_marks,
            sp.presentation_score,
            ROW_NUMBER() OVER (
                ORDER BY
                    sp.total_score DESC,
                    sp.tool_integration_score DESC,
                    sp.reasoning_score DESC,
                    sp.submitted_at ASC NULLS LAST,
                    sp.team_id::text ASC,
                    sp.project_id::text ASC
            ) AS rank_position
        FROM scored_projects sp
    ),
    upserted AS (
        INSERT INTO public.rankings (
            hackathon_id,
            project_id,
            evaluation_id,
            rank_position,
            total_score,
            score_15_marks,
            score_10_marks,
            presentation_score
        )
        SELECT
            target_hackathon_id,
            rp.project_id,
            rp.evaluation_id,
            rp.rank_position,
            rp.total_score,
            rp.score_15_marks,
            rp.score_10_marks,
            rp.presentation_score
        FROM ranked_projects rp
        ON CONFLICT (project_id) DO UPDATE
        SET
            evaluation_id = EXCLUDED.evaluation_id,
            rank_position = EXCLUDED.rank_position,
            total_score = EXCLUDED.total_score,
            score_15_marks = EXCLUDED.score_15_marks,
            score_10_marks = EXCLUDED.score_10_marks,
            presentation_score = EXCLUDED.presentation_score,
            updated_at = now()
        WHERE public.rankings.hackathon_id = target_hackathon_id
          AND public.rankings.submitted_to_admin = false
          AND public.rankings.admin_review_status NOT IN ('approved', 'published')
        RETURNING
            id,
            project_id,
            evaluation_id,
            rank_position,
            total_score,
            score_15_marks,
            score_10_marks,
            presentation_score
    )
    INSERT INTO public.ranking_audit_history (
        ranking_id,
        project_id,
        action,
        actor_id,
        previous_rank,
        new_rank,
        reason
    )
    SELECT
        u.id,
        u.project_id,
        'generated',
        auth.uid(),
        pr.rank_position,
        u.rank_position,
        CASE
            WHEN pr.id IS NULL THEN 'Initial L1 ranking generated via upsert RPC'
            ELSE 'L1 ranking regenerated via upsert RPC (manual fields preserved)'
        END
    FROM upserted u
    LEFT JOIN prev_rankings pr
        ON pr.project_id = u.project_id
    WHERE pr.id IS NULL
       OR pr.rank_position IS DISTINCT FROM u.rank_position
       OR pr.total_score IS DISTINCT FROM u.total_score
       OR pr.score_15_marks IS DISTINCT FROM u.score_15_marks
       OR pr.score_10_marks IS DISTINCT FROM u.score_10_marks
       OR pr.presentation_score IS DISTINCT FROM u.presentation_score
       OR pr.evaluation_id IS DISTINCT FROM u.evaluation_id;
END;
$$;

REVOKE ALL ON FUNCTION public.generate_l1_rankings(uuid)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.generate_l1_rankings(uuid)
TO authenticated;

-- 6. Atomic Admin-only RPC: Approve submitted rankings
CREATE OR REPLACE FUNCTION public.approve_hackathon_rankings(
    target_hackathon_id uuid,
    decision_note text DEFAULT ''
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    row_count integer := 0;
    approved_count integer := 0;
    now_ts timestamptz := now();
    clean_note text := COALESCE(NULLIF(btrim(decision_note), ''), 'Rankings approved by Admin');
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required.';
    END IF;
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'Only administrators can approve rankings.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;

    PERFORM 1 FROM public.hackathons WHERE id = target_hackathon_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Hackathon not found.';
    END IF;

    PERFORM 1 FROM public.rankings WHERE hackathon_id = target_hackathon_id FOR UPDATE;
    SELECT COUNT(*) INTO row_count FROM public.rankings WHERE hackathon_id = target_hackathon_id;
    IF row_count = 0 THEN
        RAISE EXCEPTION 'No rankings exist for this hackathon.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND admin_review_status = 'published'
    ) THEN
        RAISE EXCEPTION 'Rankings have already been published and cannot be approved again.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND admin_review_status = 'approved'
    ) THEN
        RAISE EXCEPTION 'Rankings have already been approved.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND submitted_to_admin = false
    ) THEN
        RAISE EXCEPTION 'All ranking rows must be submitted to Admin before approval.'
            USING ERRCODE = 'check_violation';
    END IF;

    WITH updated AS (
        UPDATE public.rankings
        SET
            admin_review_status = 'approved',
            admin_reviewed_by = auth.uid(),
            admin_review_note = clean_note,
            admin_reviewed_at = now_ts,
            updated_at = now_ts
        WHERE hackathon_id = target_hackathon_id
          AND submitted_to_admin = true
          AND admin_review_status IN ('pending', 'rejected')
        RETURNING id, project_id, rank_position, final_rank
    ),
    audited AS (
        INSERT INTO public.ranking_audit_history (
            ranking_id, project_id, action, actor_id, previous_rank, new_rank, reason
        )
        SELECT
            u.id,
            u.project_id,
            'approved',
            auth.uid(),
            COALESCE(u.final_rank, u.rank_position),
            COALESCE(u.final_rank, u.rank_position),
            clean_note
        FROM updated u
        RETURNING id
    )
    SELECT COUNT(*) INTO approved_count FROM updated;

    RETURN jsonb_build_object(
        'hackathonId', target_hackathon_id,
        'status', 'approved',
        'count', approved_count,
        'reviewedAt', now_ts
    );
END;
$$;

REVOKE ALL ON FUNCTION public.approve_hackathon_rankings(uuid, text)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.approve_hackathon_rankings(uuid, text)
TO authenticated;

-- 7. Atomic Admin-only RPC: Reject submitted rankings (mandatory reason)
CREATE OR REPLACE FUNCTION public.reject_hackathon_rankings(
    target_hackathon_id uuid,
    rejection_reason text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    row_count integer := 0;
    rejected_count integer := 0;
    now_ts timestamptz := now();
    clean_reason text := btrim(COALESCE(rejection_reason, ''));
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required.';
    END IF;
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'Only administrators can reject rankings.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF clean_reason = '' THEN
        RAISE EXCEPTION 'A rejection reason is required.'
            USING ERRCODE = 'check_violation';
    END IF;

    PERFORM 1 FROM public.hackathons WHERE id = target_hackathon_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Hackathon not found.';
    END IF;

    PERFORM 1 FROM public.rankings WHERE hackathon_id = target_hackathon_id FOR UPDATE;
    SELECT COUNT(*) INTO row_count FROM public.rankings WHERE hackathon_id = target_hackathon_id;
    IF row_count = 0 THEN
        RAISE EXCEPTION 'No rankings exist for this hackathon.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND admin_review_status = 'published'
    ) THEN
        RAISE EXCEPTION 'Published rankings are immutable and cannot be rejected.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND submitted_to_admin = false
    ) THEN
        RAISE EXCEPTION 'Only submitted rankings can be rejected.'
            USING ERRCODE = 'check_violation';
    END IF;

    WITH updated AS (
        UPDATE public.rankings
        SET
            admin_review_status = 'rejected',
            submitted_to_admin = false,
            admin_reviewed_by = auth.uid(),
            admin_review_note = clean_reason,
            admin_reviewed_at = now_ts,
            updated_at = now_ts
        WHERE hackathon_id = target_hackathon_id
          AND submitted_to_admin = true
          AND admin_review_status <> 'published'
        RETURNING id, project_id, rank_position, final_rank
    ),
    audited AS (
        INSERT INTO public.ranking_audit_history (
            ranking_id, project_id, action, actor_id, previous_rank, new_rank, reason
        )
        SELECT
            u.id,
            u.project_id,
            'rejected',
            auth.uid(),
            COALESCE(u.final_rank, u.rank_position),
            COALESCE(u.final_rank, u.rank_position),
            clean_reason
        FROM updated u
        RETURNING id
    )
    SELECT COUNT(*) INTO rejected_count FROM updated;

    RETURN jsonb_build_object(
        'hackathonId', target_hackathon_id,
        'status', 'rejected',
        'count', rejected_count,
        'reason', clean_reason,
        'reviewedAt', now_ts
    );
END;
$$;

REVOKE ALL ON FUNCTION public.reject_hackathon_rankings(uuid, text)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.reject_hackathon_rankings(uuid, text)
TO authenticated;

-- 8. Atomic Admin-only RPC: Publish approved rankings
CREATE OR REPLACE FUNCTION public.publish_hackathon_rankings(
    target_hackathon_id uuid,
    publish_note text DEFAULT ''
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    row_count integer := 0;
    published_count integer := 0;
    now_ts timestamptz := now();
    clean_note text := COALESCE(NULLIF(btrim(publish_note), ''), 'Official rankings published by Admin');
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required.';
    END IF;
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'Only administrators can publish rankings.'
            USING ERRCODE = 'insufficient_privilege';
    END IF;

    PERFORM 1 FROM public.hackathons WHERE id = target_hackathon_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Hackathon not found.';
    END IF;

    PERFORM 1 FROM public.rankings WHERE hackathon_id = target_hackathon_id FOR UPDATE;
    SELECT COUNT(*) INTO row_count FROM public.rankings WHERE hackathon_id = target_hackathon_id;
    IF row_count = 0 THEN
        RAISE EXCEPTION 'No rankings exist for this hackathon.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND admin_review_status = 'published'
    ) THEN
        RAISE EXCEPTION 'Rankings for this hackathon have already been published.'
            USING ERRCODE = 'check_violation';
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND (
              submitted_to_admin = false
              OR admin_review_status <> 'approved'
          )
    ) THEN
        RAISE EXCEPTION 'Rankings must be submitted and approved by Admin before publication.'
            USING ERRCODE = 'check_violation';
    END IF;

    WITH updated AS (
        UPDATE public.rankings
        SET
            admin_review_status = 'published',
            published_at = now_ts,
            published_by = auth.uid(),
            updated_at = now_ts
        WHERE hackathon_id = target_hackathon_id
          AND submitted_to_admin = true
          AND admin_review_status = 'approved'
        RETURNING id, project_id, rank_position, final_rank
    ),
    audited AS (
        INSERT INTO public.ranking_audit_history (
            ranking_id, project_id, action, actor_id, previous_rank, new_rank, reason
        )
        SELECT
            u.id,
            u.project_id,
            'published',
            auth.uid(),
            COALESCE(u.final_rank, u.rank_position),
            COALESCE(u.final_rank, u.rank_position),
            clean_note
        FROM updated u
        RETURNING id
    )
    SELECT COUNT(*) INTO published_count FROM updated;

    RETURN jsonb_build_object(
        'hackathonId', target_hackathon_id,
        'status', 'published',
        'count', published_count,
        'publishedAt', now_ts
    );
END;
$$;

REVOKE ALL ON FUNCTION public.publish_hackathon_rankings(uuid, text)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.publish_hackathon_rankings(uuid, text)
TO authenticated;

COMMIT;
