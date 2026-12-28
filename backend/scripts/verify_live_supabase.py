"""
Read-only live Supabase verification script for SA-ZVERSE-AI.

Safety guarantees:
- NEVER prints API keys, service-role keys, tokens, or user PII rows.
- Refuses placeholder credentials and warns if targeting deprecated ref `gpejmqyckrvuizpvmdsm`.
- Performs SELECT-only checks against the 26 confirmed tables + optional migration 019 columns.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.repositories.teammate_schema import CONFIRMED_TABLE_COLUMNS
from app.services.supabase_client import _is_invalid_supabase_config, get_supabase_client

EXPECTED_PROJECT_REF = "avjezfukuimxmjibcwaw"
DEPRECATED_PROJECT_REF = "gpejmqyckrvuizpvmdsm"

MIGRATION_019_CHECKS: dict[str, tuple[str, ...]] = {
    "domains": ("id", "name", "description", "is_active"),
    "profiles": ("accepted_terms", "accepted_at"),
    "teams": ("registration_code",),
    "projects": ("domain_id", "objectives"),
    "project_submissions": (
        "source_video_url",
        "copied_file_id",
        "copied_file_url",
        "copy_status",
        "drive_folder_url",
        "drive_folder_id",
    ),
    "rankings": (
        "final_rank",
        "manual_adjustment_reason",
        "submitted_to_admin",
        "submission_note",
        "updated_at",
    ),
    "ranking_audit_history": ("id", "project_id", "action", "created_at"),
}


def main() -> int:
    settings = get_settings()
    print(f"AUTH_MODE: {settings.auth_mode}")
    print(f"ENVIRONMENT: {settings.environment}")

    if _is_invalid_supabase_config(
        settings.supabase_url, settings.supabase_service_role_key
    ):
        print("BLOCKED: SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is missing or placeholder.")
        return 2

    host = urlparse(settings.supabase_url).hostname or ""
    project_ref = host.split(".")[0] if host.endswith(".supabase.co") else host
    print(f"SUPABASE_HOST: {host}")
    if project_ref == DEPRECATED_PROJECT_REF:
        print(f"ERROR: Refusing to run against deprecated project ref '{DEPRECATED_PROJECT_REF}'.")
        return 3
    if project_ref != EXPECTED_PROJECT_REF:
        print(f"WARNING: Connected ref '{project_ref}' != expected '{EXPECTED_PROJECT_REF}'.")

    client = get_supabase_client()
    print("\n=== Checking 26 confirmed tables (SELECT-only) ===")
    missing_tables: list[str] = []
    for table_name, cols in CONFIRMED_TABLE_COLUMNS.items():
        try:
            res = (
                client.table(table_name)
                .select(", ".join(cols), count="exact")
                .limit(1)
                .execute()
            )
            count = getattr(res, "count", None)
            print(f"  OK   {table_name:32s} rows={count}")
        except Exception as exc:
            missing_tables.append(table_name)
            print(f"  FAIL {table_name:32s} error={type(exc).__name__}")

    print("\n=== Checking rubric v1 ===")
    try:
        rvs = client.table("rubric_versions").select("id, version_number, approval_status").execute().data or []
        for rv in rvs:
            crits = (
                client.table("evaluation_criteria")
                .select("criterion_name, max_marks, display_order")
                .eq("rubric_version_id", rv["id"])
                .order("display_order")
                .execute()
                .data
                or []
            )
            total = sum(int(c.get("max_marks") or 0) for c in crits)
            names = [c["criterion_name"] for c in crits]
            typo = "Tool Integration and Ranking" in names
            print(
                f"  rubric v{rv['version_number']} status={rv['approval_status']} "
                f"criteria={len(crits)} total_marks={total} has_seed002_typo={typo}"
            )
    except Exception as exc:
        print(f"  FAIL rubric check: {type(exc).__name__}")

    print("\n=== Checking Migration 019 additive fields ===")
    for table_name, cols in MIGRATION_019_CHECKS.items():
        try:
            client.table(table_name).select(", ".join(cols)).limit(1).execute()
            print(f"  PRESENT {table_name} ({', '.join(cols)})")
        except Exception:
            print(f"  MISSING {table_name} ({', '.join(cols)})")

    if missing_tables:
        print(f"\nMissing or inaccessible tables: {', '.join(missing_tables)}")
        return 1
    print("\nDone (read-only checks complete).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
