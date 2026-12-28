"""
Seed sample participant, evaluator, and admin accounts into Supabase.

Usage:
    python scripts/seed_users.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.auth import hash_password  # noqa: E402
from app.services.supabase_client import get_supabase_client  # noqa: E402

SEED_USERS = [
    {
        "email": "participant@sazverse.dev",
        "username": "participant1",
        "full_name": "Demo Participant",
        "password": "Participant@123",
        "role": "participant",
        "accepted_terms": True,
    },
    {
        "email": "evaluator@sazverse.dev",
        "username": "evaluator1",
        "full_name": "Dr. Ananya Rao",
        "password": "Evaluator@123",
        "role": "evaluator",
        "accepted_terms": True,
    },
    {
        "email": "admin@sazverse.dev",
        "username": "admin1",
        "full_name": "Event Administrator",
        "password": "Admin@123",
        "role": "admin",
        "accepted_terms": True,
    },
]


def main() -> None:
    supabase = get_supabase_client()
    for user in SEED_USERS:
        existing = (
            supabase.table("users")
            .select("id, email")
            .ilike("email", user["email"])
            .limit(1)
            .execute()
        )
        if existing.data:
            print(f"[skip] {user['email']} already exists")
            continue

        supabase.table("users").insert(
            {
                "email": user["email"],
                "username": user["username"],
                "full_name": user["full_name"],
                "password_hash": hash_password(user["password"]),
                "role": user["role"],
                "accepted_terms": user["accepted_terms"],
            }
        ).execute()
        print(f"[created] {user['role']}: {user['email']} / {user['username']}")


if __name__ == "__main__":
    main()
