"""
Static SQL verification and behavioral contract tests for
`migrations/027_evaluator_ranking_revisions_and_direct_publish.sql`.

Zero live Supabase connections, zero SQL execution, zero live writes.
"""

from __future__ import annotations

import re
from pathlib import Path

MIGRATION_027 = (
    Path(__file__).resolve().parent.parent
    / "migrations"
    / "027_evaluator_ranking_revisions_and_direct_publish.sql"
)


def _sql() -> str:
    assert MIGRATION_027.is_file(), f"Missing {MIGRATION_027}"
    return MIGRATION_027.read_text(encoding="utf-8")


def _function_body(sql: str, signature_prefix: str) -> str:
    pattern = re.compile(
        rf"CREATE OR REPLACE FUNCTION\s+{re.escape(signature_prefix)}\b[\s\S]*?AS \$\$([\s\S]*?)\$\$;",
        re.IGNORECASE,
    )
    match = pattern.search(sql)
    assert match, f"Function {signature_prefix} not found in Migration 027"
    return match.group(1)


def test_migration_027_transaction_and_scope():
    sql = _sql()
    assert "BEGIN;" in sql
    assert "COMMIT;" in sql
    funcs = re.findall(r"CREATE OR REPLACE FUNCTION\s+([a-zA-Z0-9_.]+)", sql)
    assert funcs == [
        "public.generate_l1_rankings",
        "public.publish_hackathon_rankings",
    ]
    assert sql.count("SECURITY DEFINER") == 2
    code_lines = [line for line in sql.splitlines() if not line.strip().startswith("--")]
    assert sum(1 for line in code_lines if "SET search_path = ''" in line) == 2
    assert sql.count("REVOKE ALL ON FUNCTION") == 2
    assert sql.count("GRANT EXECUTE ON FUNCTION") == 2


def test_generate_l1_rankings_evaluator_only_and_preserves_tie_breaks():
    sql = _sql()
    body = _function_body(sql, "public.generate_l1_rankings")

    # Strictly non-admin evaluator-only guard (excludes Admin even if is_evaluator() is true for Admin)
    assert "NOT public.is_admin()" in body
    assert "public.is_evaluator()" in body
    assert "ev.profile_id = auth.uid()" in body
    assert "p.hackathon_id = target_hackathon_id" in body
    assert "AND ea.evaluation_level = 'L1'" in body

    # Duplicate finalized L1 detection does NOT join evaluation_scores
    dup_block = body.split("multiple finalized L1 evaluations", 1)[0].rsplit("IF EXISTS", 1)[1]
    assert "evaluation_scores" not in dup_block
    assert "evaluation_criteria" not in dup_block
    assert "COUNT(DISTINCT e.id) > 1" in dup_block

    # Stale protected ranking rows (submitted/approved/published/manual) fail closed
    assert "r.submitted_to_admin = true" in body
    assert "r.admin_review_status IN ('approved', 'published')" in body
    assert "no longer have a finalized L1 evaluation" in body

    # Published rankings remain permanently immutable
    assert "r.admin_review_status = 'published'" in body
    assert "public.rankings.admin_review_status <> 'published'" in body

    # Controlled revision only when newly finalized L1 project is missing
    assert "has_submitted AND NOT has_newly_eligible" in body
    assert "has_submitted AND has_newly_eligible" in body

    # Resets submission status so evaluator must explicitly resubmit revised sheet
    assert "submitted_to_admin = false" in body

    # INSERT still sets admin_review_status = 'pending' for new rows
    insert_clause = body.split("INSERT INTO public.rankings (", 1)[1].split("ON CONFLICT", 1)[0]
    assert "admin_review_status" in insert_clause
    assert "'pending'" in insert_clause

    # Manual adjustment fields AND admin-controlled fields are NOT overwritten in ON CONFLICT DO UPDATE
    # (preserves compatibility with `protect_ranking_admin_fields()` trigger)
    update_clause = body.split("ON CONFLICT (project_id) DO UPDATE", 1)[1].split("RETURNING", 1)[0]
    update_set_clause = update_clause.split("WHERE", 1)[0]
    assert "final_rank" not in update_set_clause
    assert "manual_adjustment_reason" not in update_set_clause
    assert "admin_review_status" not in update_set_clause
    assert "admin_reviewed_by" not in update_set_clause
    assert "admin_review_note" not in update_set_clause
    assert "admin_reviewed_at" not in update_set_clause
    assert "published_at" not in update_set_clause
    assert "published_by" not in update_set_clause
    assert "submitted_to_admin = false" in update_set_clause

    # Exact Migration 023 tie-break sequence preserved
    order_clause = (
        "ORDER BY\n"
        "                    sp.total_score DESC,\n"
        "                    sp.tool_integration_score DESC,\n"
        "                    sp.reasoning_score DESC,\n"
        "                    sp.submitted_at ASC NULLS LAST,\n"
        "                    sp.team_id::text ASC,\n"
        "                    sp.project_id::text ASC"
    )
    assert order_clause in body

    # Audit history appended, never deleted
    assert "INSERT INTO public.ranking_audit_history" in body
    assert "DELETE FROM public.ranking_audit_history" not in body

    # Rubric score completeness + rubric_version_id join + duplicate/unexpected score guards
    assert "missing required rubric criterion scores" in body
    assert "ec.rubric_version_id = e.rubric_version_id" in body
    assert "es.criterion_id = ec.id" in body
    assert "es.score IS NOT NULL" in body
    assert "AND es.rubric_version_id = e.rubric_version_id" in body
    assert "AND ec.rubric_version_id = e.rubric_version_id" in body
    assert "GROUP BY e.id, es.criterion_id" in body
    assert "duplicate score rows for the same criterion" in body
    assert "es.rubric_version_id IS DISTINCT FROM e.rubric_version_id" in body
    assert "contain score rows that do not match the evaluation rubric version" in body


def test_publish_hackathon_rankings_direct_admin_only_guards():
    sql = _sql()
    body = _function_body(sql, "public.publish_hackathon_rankings")

    # Admin-only authorization
    assert "auth.uid() IS NULL" in body
    assert "public.is_admin()" in body

    # Blocks already-published, NULL/unsubmitted, NULL/rejected review status, duplicate, incomplete scores, incomplete sheet, stale/mismatched evaluation_id
    assert "admin_review_status = 'published'" in body
    assert "submitted_to_admin IS NOT TRUE" in body
    assert "admin_review_status IS NULL" in body
    assert "admin_review_status = 'rejected'" in body
    assert "submitted_to_admin IS TRUE" in body
    assert "admin_review_status IS NOT NULL" in body
    assert "multiple finalized L1 evaluations" in body
    assert "missing required rubric criterion scores" in body
    assert "GROUP BY e.id, es.criterion_id" in body
    assert "duplicate score rows for the same criterion" in body
    assert "es.rubric_version_id IS DISTINCT FROM e.rubric_version_id" in body
    assert "contain score rows that do not match the evaluation rubric version" in body
    assert "Cannot publish incomplete rankings" in body
    assert "Cannot publish stale or mismatched rankings" in body
    assert "r.evaluation_id IS NOT NULL" in body
    assert "e.id = r.evaluation_id" in body
    assert "IF published_count <> row_count THEN" in body
    assert "Direction A" in sql
    assert "Direction B" in sql

    # Atomic publish without recalculating or reordering
    assert "rank_position = " not in body
    assert "final_rank = " not in body
    assert "published_at = now_ts" in body
    assert "published_by = auth.uid()" in body
    assert "'published'" in body


def test_expected_tie_break_order_for_live_teams():
    """Verify the exact SQL tie-break tuple ranks TEST_DRIVE_COPY_SOLO #1 and Testing #2."""
    teams = [
        {
            "team_name": "Testing",
            "total_score": 54.0,
            "tool_integration_score": 5.0,
            "reasoning_score": 15.0,
            "submitted_at": "2026-12-27T14:05:17.938211+00:00",
            "team_id": "5263c435-724f-4ab9-bec5-85a7965b9f50",
            "project_id": "7c80d7c8-fbc8-4165-bdab-c192109b5449",
        },
        {
            "team_name": "TEST_DRIVE_COPY_SOLO",
            "total_score": 54.0,
            "tool_integration_score": 9.0,
            "reasoning_score": 4.0,
            "submitted_at": "2026-12-26T18:58:56.112822+00:00",
            "team_id": "09a7fc16-7d0e-4412-8b64-c6dbb3795306",
            "project_id": "54789369-d137-4850-b452-91eebc6cde1c",
        },
    ]
    ranked = sorted(
        teams,
        key=lambda t: (
            -t["total_score"],
            -t["tool_integration_score"],
            -t["reasoning_score"],
            t["submitted_at"],
            t["team_id"],
            t["project_id"],
        ),
    )
    assert [(i + 1, t["team_name"]) for i, t in enumerate(ranked)] == [
        (1, "TEST_DRIVE_COPY_SOLO"),
        (2, "Testing"),
    ]


def test_incomplete_finalized_evaluation_rejected_by_completeness_contract():
    """Mirror the SQL NOT EXISTS completeness predicate against rubric criteria."""
    rubric_criteria = {f"c{i}" for i in range(1, 9)}

    def _is_complete(scores_by_criterion: dict[str, float | None]) -> bool:
        if not rubric_criteria:
            return False
        return all(
            cid in scores_by_criterion and scores_by_criterion[cid] is not None
            for cid in rubric_criteria
        )

    assert _is_complete({f"c{i}": 5.0 for i in range(1, 9)}) is True
    assert _is_complete({}) is False  # zero evaluation_scores rows
    assert _is_complete({f"c{i}": 5.0 for i in range(1, 8)}) is False  # missing 1 criterion
    assert _is_complete({**{f"c{i}": 5.0 for i in range(1, 9)}, "c8": None}) is False  # NULL score


# ---------------------------------------------------------------------------
# Behavioral fixture mirroring Migration 027 SQL validation ordering
# ---------------------------------------------------------------------------

def _validate_l1_score_integrity(
    *,
    projects: list[dict],
    assignments: list[dict],
    evaluations: list[dict],
    criteria: list[dict],
    scores: list[dict],
    hackathon_id: str,
) -> list[str]:
    """
    Execute the exact fail-closed validation predicates of Migration 027:
      1. Duplicate finalized L1 evaluations per project (independent of scores)
      2. Duplicate score rows for the same (evaluation_id, criterion_id)
      3. Score rows with mismatched rubric_version_id or nonexistent criterion
      4. Missing required rubric criterion scores (or NULL score)
    Returns list of error codes raised (empty list == valid).
    """
    errors: list[str] = []
    hack_pids = {p["id"] for p in projects if p["hackathon_id"] == hackathon_id}
    l1_assign_by_id = {
        a["id"]: a
        for a in assignments
        if a["project_id"] in hack_pids and a["evaluation_level"] == "L1"
    }
    finalized_evals = [
        e
        for e in evaluations
        if e["assignment_id"] in l1_assign_by_id and e["evaluation_status"] == "finalized"
    ]

    # 1. Duplicate finalized L1 evaluations (independent of evaluation_scores)
    evals_by_pid: dict[str, set[str]] = {}
    for e in finalized_evals:
        pid = l1_assign_by_id[e["assignment_id"]]["project_id"]
        evals_by_pid.setdefault(pid, set()).add(e["id"])
    if any(len(eids) > 1 for eids in evals_by_pid.values()):
        errors.append("duplicate_finalized_l1_evaluations")

    valid_criteria_by_rv: dict[str, set[str]] = {}
    for c in criteria:
        valid_criteria_by_rv.setdefault(c["rubric_version_id"], set()).add(c["id"])

    for e in finalized_evals:
        ev_scores = [s for s in scores if s["evaluation_id"] == e["id"]]
        rv = e["rubric_version_id"]

        # 2. Duplicate score rows for same (evaluation_id, criterion_id)
        seen_cids: set[str] = set()
        for s in ev_scores:
            if s["criterion_id"] in seen_cids:
                errors.append("duplicate_score_row")
                break
            seen_cids.add(s["criterion_id"])

        # 3. Mismatched rubric_version_id or nonexistent/invalid criterion
        for s in ev_scores:
            if s.get("rubric_version_id") != rv or s["criterion_id"] not in valid_criteria_by_rv.get(rv, set()):
                errors.append("mismatched_or_invalid_score_row")
                break

        # 4. Missing required rubric criterion scores (or NULL score)
        req_cids = valid_criteria_by_rv.get(rv, set())
        if not req_cids or any(
            not any(
                s["criterion_id"] == cid and s.get("rubric_version_id") == rv and s.get("score") is not None
                for s in ev_scores
            )
            for cid in req_cids
        ):
            errors.append("missing_required_criterion_score")

    return errors


def _base_behavioral_fixture():
    projects = [{"id": "p1", "hackathon_id": "h1", "team_id": "t1"}]
    assignments = [{"id": "a1", "project_id": "p1", "evaluation_level": "L1"}]
    evaluations = [
        {"id": "e1", "assignment_id": "a1", "rubric_version_id": "rv1", "evaluation_status": "finalized"}
    ]
    criteria = [
        {"id": "c1", "rubric_version_id": "rv1"},
        {"id": "c2", "rubric_version_id": "rv1"},
    ]
    scores = [
        {"evaluation_id": "e1", "rubric_version_id": "rv1", "criterion_id": "c1", "score": 10.0},
        {"evaluation_id": "e1", "rubric_version_id": "rv1", "criterion_id": "c2", "score": 15.0},
    ]
    return projects, assignments, evaluations, criteria, scores


def test_behavioral_valid_fixture_passes():
    p, a, e, c, s = _base_behavioral_fixture()
    assert _validate_l1_score_integrity(
        projects=p, assignments=a, evaluations=e, criteria=c, scores=s, hackathon_id="h1"
    ) == []


def test_behavioral_rejects_duplicate_score_rows_for_same_criterion():
    p, a, e, c, s = _base_behavioral_fixture()
    s.append({"evaluation_id": "e1", "rubric_version_id": "rv1", "criterion_id": "c1", "score": 10.0})
    errs = _validate_l1_score_integrity(
        projects=p, assignments=a, evaluations=e, criteria=c, scores=s, hackathon_id="h1"
    )
    assert "duplicate_score_row" in errs


def test_behavioral_rejects_mismatched_rubric_version_score_row():
    p, a, e, c, s = _base_behavioral_fixture()
    s.append({"evaluation_id": "e1", "rubric_version_id": "rv_OLD", "criterion_id": "c1", "score": 5.0})
    errs = _validate_l1_score_integrity(
        projects=p, assignments=a, evaluations=e, criteria=c, scores=s, hackathon_id="h1"
    )
    assert "mismatched_or_invalid_score_row" in errs


def test_behavioral_rejects_nonexistent_or_invalid_criterion():
    p, a, e, c, s = _base_behavioral_fixture()
    s.append({"evaluation_id": "e1", "rubric_version_id": "rv1", "criterion_id": "c_FAKE", "score": 5.0})
    errs = _validate_l1_score_integrity(
        projects=p, assignments=a, evaluations=e, criteria=c, scores=s, hackathon_id="h1"
    )
    assert "mismatched_or_invalid_score_row" in errs


def test_behavioral_detects_duplicate_finalized_evals_without_score_rows():
    p, a, e, c, _ = _base_behavioral_fixture()
    a.append({"id": "a2", "project_id": "p1", "evaluation_level": "L1"})
    e.append({"id": "e2", "assignment_id": "a2", "rubric_version_id": "rv1", "evaluation_status": "finalized"})
    # Zero evaluation_scores rows for EITHER evaluation
    errs = _validate_l1_score_integrity(
        projects=p, assignments=a, evaluations=e, criteria=c, scores=[], hackathon_id="h1"
    )
    assert "duplicate_finalized_l1_evaluations" in errs


def test_score_validation_executes_before_any_ranking_mutation_in_both_rpcs():
    sql = _sql()
    gen_body = _function_body(sql, "public.generate_l1_rankings")
    pub_body = _function_body(sql, "public.publish_hackathon_rankings")

    # generate_l1_rankings: all integrity guards appear strictly before DELETE/INSERT/UPDATE
    gen_first_mutation = min(
        gen_body.index("DELETE FROM public.rankings"),
        gen_body.index("INSERT INTO public.rankings"),
    )
    assert gen_body.index("multiple finalized L1 evaluations") < gen_first_mutation
    assert gen_body.index("missing required rubric criterion scores") < gen_first_mutation
    assert gen_body.index("duplicate score rows for the same criterion") < gen_first_mutation
    assert gen_body.index("do not match the evaluation rubric version") < gen_first_mutation

    # publish_hackathon_rankings: all integrity guards appear strictly before UPDATE
    pub_first_mutation = pub_body.index("UPDATE public.rankings")
    assert pub_body.index("multiple finalized L1 evaluations") < pub_first_mutation
    assert pub_body.index("missing required rubric criterion scores") < pub_first_mutation
    assert pub_body.index("duplicate score rows for the same criterion") < pub_first_mutation
    assert pub_body.index("do not match the evaluation rubric version") < pub_first_mutation


def test_migration_027_preserves_migration_023_scoring_and_tie_break_clause():
    mig_023 = (
        Path(__file__).resolve().parent.parent
        / "migrations"
        / "023_align_ranking_tie_breaks.sql"
    ).read_text(encoding="utf-8")
    mig_027 = _sql()

    # Exact submission timestamp source matches Migration 023
    ts_subquery = (
        "MIN(submitted_at) AS submitted_at\n"
        "            FROM public.project_submissions\n"
        "            WHERE submitted_at IS NOT NULL\n"
        "              AND submission_status IN ('submitted', 'under_review', 'evaluated')\n"
        "            GROUP BY project_id"
    )
    assert ts_subquery in mig_023
    assert ts_subquery in mig_027

    # Exact ROW_NUMBER tie-break ORDER BY matches Migration 023
    order_by = (
        "ORDER BY\n"
        "                    sp.total_score DESC,\n"
        "                    sp.tool_integration_score DESC,\n"
        "                    sp.reasoning_score DESC,\n"
        "                    sp.submitted_at ASC NULLS LAST,\n"
        "                    sp.team_id::text ASC,\n"
        "                    sp.project_id::text ASC"
    )
    assert order_by in mig_023
    assert order_by in mig_027

    # Exact criterion names match Migration 023
    for criterion_name in (
        "'Tool Integration and Action'",
        "'Reasoning and Decision-Making'",
        "'Presentation'",
    ):
        assert criterion_name in mig_023
        assert criterion_name in mig_027


def test_behavioral_generate_l1_rankings_authorization_scope():
    """Mirror the exact Migration 027 authorization predicate for generate_l1_rankings()."""
    def _is_authorized(
        *,
        uid: str | None,
        is_admin: bool,
        is_evaluator: bool,
        assignments: list[dict],
        target_hackathon_id: str,
    ) -> bool:
        if not uid:
            return False
        if is_admin or not is_evaluator:
            return False
        return any(
            a["profile_id"] == uid
            and a["hackathon_id"] == target_hackathon_id
            and a["evaluation_level"] == "L1"
            for a in assignments
        )

    base_assignments = [
        {"profile_id": "eval-l1", "hackathon_id": "h1", "evaluation_level": "L1"},
        {"profile_id": "eval-l2-only", "hackathon_id": "h1", "evaluation_level": "L2"},
        {"profile_id": "eval-other-hack", "hackathon_id": "h2", "evaluation_level": "L1"},
    ]

    # 1. L1-assigned evaluator in target hackathon -> ALLOWED
    assert _is_authorized(uid="eval-l1", is_admin=False, is_evaluator=True, assignments=base_assignments, target_hackathon_id="h1") is True
    # 2. L2-only assignment -> DENIED
    assert _is_authorized(uid="eval-l2-only", is_admin=False, is_evaluator=True, assignments=base_assignments, target_hackathon_id="h1") is False
    # 3. Assigned to another hackathon -> DENIED
    assert _is_authorized(uid="eval-other-hack", is_admin=False, is_evaluator=True, assignments=base_assignments, target_hackathon_id="h1") is False
    # 4. Administrator excluded even if also evaluator & assigned -> DENIED
    assert _is_authorized(uid="eval-l1", is_admin=True, is_evaluator=True, assignments=base_assignments, target_hackathon_id="h1") is False
    # 5. Unauthenticated / participant -> DENIED
    assert _is_authorized(uid=None, is_admin=False, is_evaluator=True, assignments=base_assignments, target_hackathon_id="h1") is False
    assert _is_authorized(uid="eval-l1", is_admin=False, is_evaluator=False, assignments=base_assignments, target_hackathon_id="h1") is False
