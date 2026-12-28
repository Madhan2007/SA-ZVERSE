-- ============================================================================
-- SA-ZVERSE-AI — Migration 023: Align L1 Ranking Tie-Break Rules (Deterministic ROW_NUMBER)
-- Target Supabase Project Ref: avjezfukuimxmjibcwaw
-- Prerequisite: migrations 001–022
--
-- STATUS: PREPARED FORWARD MIGRATION — NOT EXECUTED YET.
-- Safe properties:
--   - Does NOT overwrite migration 018_generate_rankings.sql.
--   - Replaces public.generate_l1_rankings(uuid) with an upsert-based RPC
--     (INSERT ... ON CONFLICT (project_id) DO UPDATE) that preserves:
--       * id (keeps ranking_audit_history.ranking_id linked)
--       * created_at
--       * final_rank
--       * manual_adjustment_reason
--       * submitted_to_admin
--       * submission_note
--   - Blocks regeneration (check_violation) when submitted_to_admin = true.
--   - Blocks regeneration (check_violation) when a project has multiple
--     finalized L1 evaluations (current SA-ZVERSE-AI rules allow one L1
--     evaluator per project; fails closed rather than picking arbitrarily).
--   - Blocks regeneration (check_violation) when a manually adjusted row would
--     drop out because its project no longer has a finalized L1 evaluation.
--   - Deletes only stale UNPROTECTED rows whose evaluation is no longer finalized
--     (compatible with migration 019's rankings_protect_manual_and_submitted trigger).
--   - Writes 'generated' audit rows to public.ranking_audit_history for newly
--     created rankings or changes to rank_position, total_score, score_15_marks,
--     score_10_marks, presentation_score, or evaluation_id.
--   - Keeps max_team_size = 2 and rubric approval_status completely untouched.
-- ============================================================================

BEGIN;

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

    -- Block regeneration once any ranking row for this hackathon has been submitted to Admin.
    IF EXISTS (
        SELECT 1
        FROM public.rankings r
        WHERE r.hackathon_id = target_hackathon_id
          AND r.submitted_to_admin = true
    ) THEN
        RAISE EXCEPTION
            'Cannot regenerate rankings for hackathon %: rankings have already been submitted to Admin.',
            target_hackathon_id
            USING ERRCODE = 'check_violation';
    END IF;

    -- Fail closed if more than one finalized L1 evaluation exists for the same project.
    -- Existing SA-ZVERSE-AI requirements specify one L1 evaluator per project; do not
    -- silently pick an arbitrary evaluation or invent an unapproved averaging rule.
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
    -- Protected rows are guaranteed by the guards above to remain present in scored_projects.
    -- ranking_audit_history rows stay preserved because ranking_id uses ON DELETE SET NULL
    -- and project_id uses ON DELETE RESTRICT (migration 019).
    DELETE FROM public.rankings r
    WHERE r.hackathon_id = target_hackathon_id
      AND r.final_rank IS NULL
      AND r.manual_adjustment_reason IS NULL
      AND r.submitted_to_admin = false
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

    -- Upsert computed L1 ranking fields while preserving id, manual adjustments, and submission metadata.
    -- Log 'generated' entries into ranking_audit_history for newly inserted or changed rows.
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
                FILTER (
                    WHERE ec.criterion_name = 'Presentation'
                ), 0) AS presentation_score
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

COMMIT;
