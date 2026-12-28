-- ============================================================================
-- Migration 027: Evaluator-Controlled Ranking Revisions & Direct Admin Publish
-- ============================================================================
-- Purpose:
--   1. public.generate_l1_rankings(target_hackathon_id uuid)
--      - Strictly restricts execution to authenticated non-admin evaluators
--        assigned to at least one project in the target hackathon
--        (`NOT public.is_admin() AND public.is_evaluator() AND assigned`).
--      - Detects duplicate finalized L1 evaluations directly from
--        `projects` + `evaluator_assignments` + `evaluations` (without
--        depending on `evaluation_scores` rows).
--      - Keeps published rankings permanently immutable.
--      - Fails closed if any protected ranking row (manually adjusted,
--        submitted, approved, or published) no longer has a finalized L1
--        evaluation — never silently deletes or leaves stale protected rows.
--      - Allows regenerating a submitted (but unpublished) ranking ONLY when
--        at least one newly finalized L1 project is missing from public.rankings.
--      - Recalculates the COMPLETE eligible set using the exact Migration 023
--        deterministic ROW_NUMBER() tie-break ordering.
--      - Preserves manual adjustment fields (final_rank, manual_adjustment_reason)
--        and ALL existing ranking_audit_history rows.
--      - Resets submitted_to_admin = false on the revised sheet so the evaluator
--        must review and explicitly resubmit the complete ranking.
--   2. public.publish_hackathon_rankings(target_hackathon_id uuid, publish_note text)
--      - Admin-only, atomic, irreversible publication of the latest complete
--        Evaluator-submitted ranking WITHOUT requiring a separate approval step.
--      - Rejects unsubmitted, rejected, or already-published ranking sheets.
--      - Validates completeness in BOTH directions:
--          (a) Every finalized L1 project has a ranking row.
--          (b) Every ranking row belongs to a finalized L1 project.
--      - Never recalculates or reorders rankings.
--
-- Does NOT modify migrations 019-026.
-- NOT EXECUTED automatically — review before applying in Supabase SQL Editor.
-- ============================================================================

BEGIN;

-- 1. Evaluator-only ranking generation & controlled revision RPC
CREATE OR REPLACE FUNCTION public.generate_l1_rankings(
    target_hackathon_id uuid
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    has_submitted boolean := false;
    has_newly_eligible boolean := false;
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required.';
    END IF;

    -- Strictly non-admin evaluators assigned to this hackathon only.
    -- Explicitly excludes Admin even if `public.is_evaluator()` returns true for admins.
    IF NOT (
        NOT public.is_admin()
        AND public.is_evaluator()
        AND EXISTS (
            SELECT 1
            FROM public.evaluators ev
            JOIN public.evaluator_assignments ea
                ON ea.evaluator_id = ev.id
            JOIN public.projects p
                ON p.id = ea.project_id
            WHERE ev.profile_id = auth.uid()
              AND p.hackathon_id = target_hackathon_id
              AND ea.evaluation_level = 'L1'
        )
    ) THEN
        RAISE EXCEPTION 'Only non-admin evaluators assigned to this hackathon can generate or revise rankings.'
            USING ERRCODE = 'insufficient_privilege';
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

    -- Published rankings are permanently immutable.
    IF EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND r.admin_review_status = 'published'
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: official results have already been published.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any duplicate finalized L1 evaluations exist for the same project.
    -- Checked directly against evaluations + evaluator_assignments (independent of evaluation_scores).
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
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

    -- Fail closed if any finalized L1 evaluation is missing required rubric criterion scores.
    -- Uses only confirmed schema columns (rubric_version_id, criterion_id, score).
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
          AND (
              NOT EXISTS (
                  SELECT 1
                  FROM public.evaluation_criteria ec
                  WHERE ec.rubric_version_id = e.rubric_version_id
              )
              OR EXISTS (
                  SELECT 1
                  FROM public.evaluation_criteria ec
                  WHERE ec.rubric_version_id = e.rubric_version_id
                    AND NOT EXISTS (
                        SELECT 1
                        FROM public.evaluation_scores es
                        WHERE es.evaluation_id = e.id
                          AND es.rubric_version_id = e.rubric_version_id
                          AND es.criterion_id = ec.id
                          AND es.score IS NOT NULL
                    )
              )
          )
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: one or more finalized L1 evaluations are missing required rubric criterion scores.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any finalized L1 evaluation has duplicate score rows for the same criterion.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        JOIN public.evaluation_scores es
            ON es.evaluation_id = e.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
        GROUP BY e.id, es.criterion_id
        HAVING COUNT(*) > 1
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: one or more finalized L1 evaluations have duplicate score rows for the same criterion.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any finalized L1 evaluation has score rows outside its exact rubric version.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        JOIN public.evaluation_scores es
            ON es.evaluation_id = e.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
          AND (
              es.rubric_version_id IS DISTINCT FROM e.rubric_version_id
              OR NOT EXISTS (
                  SELECT 1
                  FROM public.evaluation_criteria ec
                  WHERE ec.id = es.criterion_id
                    AND ec.rubric_version_id = e.rubric_version_id
              )
          )
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: one or more finalized L1 evaluations contain score rows that do not match the evaluation rubric version.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any PROTECTED ranking row (manually adjusted, submitted,
    -- approved, or published) no longer corresponds to a finalized L1 evaluation.
    -- Never silently delete or leave stale protected rows in the active ranking sheet.
    IF EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND (
              r.final_rank IS NOT NULL
              OR r.manual_adjustment_reason IS NOT NULL
              OR r.submitted_to_admin = true
              OR r.admin_review_status IN ('approved', 'published')
          )
          AND NOT EXISTS (
              SELECT 1
              FROM public.projects p
              JOIN public.evaluator_assignments ea
                  ON ea.project_id = p.id
              JOIN public.evaluations e
                  ON e.assignment_id = ea.id
              WHERE p.id = r.project_id
                AND p.hackathon_id = target_hackathon_id
                AND ea.evaluation_level = 'L1'
                AND e.evaluation_status = 'finalized'
          )
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: one or more submitted, approved, or manually adjusted ranking rows no longer have a finalized L1 evaluation. Resolve or refinalize them first.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    SELECT EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND r.submitted_to_admin = true
    )
    INTO has_submitted;

    SELECT EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
          AND NOT EXISTS (
              SELECT 1
              FROM public.rankings r
              WHERE r.hackathon_id = target_hackathon_id
                AND r.project_id = p.id
          )
    )
    INTO has_newly_eligible;

    -- Keep a submitted ranking locked unless a newly finalized L1 project is missing.
    IF has_submitted AND NOT has_newly_eligible THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: rankings are already submitted and no newly finalized L1 projects are pending inclusion.',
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
            r.presentation_score,
            r.submitted_to_admin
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
           AND es.rubric_version_id = e.rubric_version_id
        JOIN public.evaluation_criteria ec
            ON ec.id = es.criterion_id
           AND ec.rubric_version_id = e.rubric_version_id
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
            presentation_score,
            submitted_to_admin,
            admin_review_status
        )
        SELECT
            target_hackathon_id,
            rp.project_id,
            rp.evaluation_id,
            rp.rank_position,
            rp.total_score,
            rp.score_15_marks,
            rp.score_10_marks,
            rp.presentation_score,
            false,
            'pending'
        FROM ranked_projects rp
        ON CONFLICT (project_id) DO UPDATE
        SET
            evaluation_id = EXCLUDED.evaluation_id,
            rank_position = EXCLUDED.rank_position,
            total_score = EXCLUDED.total_score,
            score_15_marks = EXCLUDED.score_15_marks,
            score_10_marks = EXCLUDED.score_10_marks,
            presentation_score = EXCLUDED.presentation_score,
            submitted_to_admin = false,
            updated_at = now()
        WHERE public.rankings.hackathon_id = target_hackathon_id
          AND public.rankings.admin_review_status <> 'published'
          AND (
              public.rankings.submitted_to_admin = false
              OR (has_submitted AND has_newly_eligible)
          )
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
            WHEN has_submitted AND has_newly_eligible THEN 'Ranking revised to include newly finalized L1 project(s); resubmission required (manual fields preserved)'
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
       OR pr.evaluation_id IS DISTINCT FROM u.evaluation_id
       OR (has_submitted AND has_newly_eligible AND pr.submitted_to_admin = true);
END;
$$;

REVOKE ALL ON FUNCTION public.generate_l1_rankings(uuid)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.generate_l1_rankings(uuid)
TO authenticated;

-- 2. Direct Admin-only official publication RPC (no approval step required)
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

    -- Require every ranking row to be submitted (NULL-safe) and have a valid non-rejected status.
    IF EXISTS (
        SELECT 1 FROM public.rankings
        WHERE hackathon_id = target_hackathon_id
          AND (
              submitted_to_admin IS NOT TRUE
              OR admin_review_status IS NULL
              OR admin_review_status = 'rejected'
          )
    ) THEN
        RAISE EXCEPTION 'All ranking rows must be submitted by the Evaluator and cannot have a NULL or rejected review status before publication.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any duplicate finalized L1 evaluations exist for the same project.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
        GROUP BY p.id
        HAVING COUNT(DISTINCT e.id) > 1
    ) THEN
        RAISE EXCEPTION 'Cannot publish rankings: one or more projects have multiple finalized L1 evaluations.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any finalized L1 evaluation is missing required rubric criterion scores.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
          AND (
              NOT EXISTS (
                  SELECT 1
                  FROM public.evaluation_criteria ec
                  WHERE ec.rubric_version_id = e.rubric_version_id
              )
              OR EXISTS (
                  SELECT 1
                  FROM public.evaluation_criteria ec
                  WHERE ec.rubric_version_id = e.rubric_version_id
                    AND NOT EXISTS (
                        SELECT 1
                        FROM public.evaluation_scores es
                        WHERE es.evaluation_id = e.id
                          AND es.rubric_version_id = e.rubric_version_id
                          AND es.criterion_id = ec.id
                          AND es.score IS NOT NULL
                    )
              )
          )
    ) THEN
        RAISE EXCEPTION 'Cannot publish rankings: one or more finalized L1 evaluations are missing required rubric criterion scores.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any finalized L1 evaluation has duplicate score rows for the same criterion.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        JOIN public.evaluation_scores es
            ON es.evaluation_id = e.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
        GROUP BY e.id, es.criterion_id
        HAVING COUNT(*) > 1
    ) THEN
        RAISE EXCEPTION 'Cannot publish rankings: one or more finalized L1 evaluations have duplicate score rows for the same criterion.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if any finalized L1 evaluation has score rows outside its exact rubric version.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        JOIN public.evaluation_scores es
            ON es.evaluation_id = e.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
          AND (
              es.rubric_version_id IS DISTINCT FROM e.rubric_version_id
              OR NOT EXISTS (
                  SELECT 1
                  FROM public.evaluation_criteria ec
                  WHERE ec.id = es.criterion_id
                    AND ec.rubric_version_id = e.rubric_version_id
              )
          )
    ) THEN
        RAISE EXCEPTION 'Cannot publish rankings: one or more finalized L1 evaluations contain score rows that do not match the evaluation rubric version.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Completeness check (Direction A): Every finalized L1 project must have a ranking row.
    IF EXISTS (
        SELECT 1
        FROM public.projects p
        JOIN public.evaluator_assignments ea
            ON ea.project_id = p.id
        JOIN public.evaluations e
            ON e.assignment_id = ea.id
        WHERE p.hackathon_id = target_hackathon_id
          AND ea.evaluation_level = 'L1'
          AND e.evaluation_status = 'finalized'
          AND NOT EXISTS (
              SELECT 1
              FROM public.rankings r
              WHERE r.hackathon_id = target_hackathon_id
                AND r.project_id = p.id
          )
    ) THEN
        RAISE EXCEPTION 'Cannot publish incomplete rankings: one or more finalized L1 projects are missing from the submitted ranking sheet.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Completeness check (Direction B): Every ranking row must belong to an
    -- eligible finalized L1 project AND reference its exact finalized evaluation_id.
    IF EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND NOT EXISTS (
              SELECT 1
              FROM public.projects p
              JOIN public.evaluator_assignments ea
                  ON ea.project_id = p.id
              JOIN public.evaluations e
                  ON e.assignment_id = ea.id
              WHERE p.id = r.project_id
                AND p.hackathon_id = target_hackathon_id
                AND ea.evaluation_level = 'L1'
                AND e.evaluation_status = 'finalized'
                AND r.evaluation_id IS NOT NULL
                AND e.id = r.evaluation_id
          )
    ) THEN
        RAISE EXCEPTION 'Cannot publish stale or mismatched rankings: one or more ranking rows do not match the exact finalized L1 evaluation for their project.'
            USING ERRCODE = 'check_violation';
    END IF;

    -- Publish atomically without recalculating or reordering evaluator ranks.
    WITH updated AS (
        UPDATE public.rankings
        SET
            admin_review_status = 'published',
            published_at = now_ts,
            published_by = auth.uid(),
            updated_at = now_ts
        WHERE hackathon_id = target_hackathon_id
          AND submitted_to_admin IS TRUE
          AND admin_review_status IS NOT NULL
          AND admin_review_status <> 'published'
          AND admin_review_status <> 'rejected'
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

    -- Fail closed and roll back transaction if not every ranking row was published.
    IF published_count <> row_count THEN
        RAISE EXCEPTION
            'Publication aborted: expected to publish % ranking row(s), but updated % row(s).',
            row_count,
            published_count
            USING ERRCODE = 'check_violation';
    END IF;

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
