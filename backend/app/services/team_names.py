"""Team names are unique across registrations, regardless of case or spacing."""
from typing import Any
from uuid import UUID, uuid5

from fastapi import HTTPException

from app.repositories.teammate_schema import fetch_all_rows

# Keep this namespace stable across deployments. New registrations for the same
# name compete for one primary key even when handled by separate workers.
_TEAM_NAMESPACE = UUID("6fb02de0-5739-43a2-803d-17969c43887b")
NAME_TAKEN = "This team name is already taken. Choose a different name."


def display_name(name: str) -> str:
    return " ".join(name.split())


def name_key(name: str) -> str:
    return display_name(name).casefold()


def name_available(client: Any, name: str) -> bool:
    key = name_key(name)
    if not key:
        raise HTTPException(422, "Enter a team name.")
    # Existing teams have random UUIDs. Include them without changing their IDs.
    rows = fetch_all_rows(client, "teams", "team_name", order_by="id")
    return not any(name_key(row.get("team_name") or "") == key for row in rows)


def require_available_name(client: Any, name: str) -> None:
    if not name_available(client, name):
        raise HTTPException(409, NAME_TAKEN)


def named_team(name: str) -> dict[str, str]:
    return {"id": str(uuid5(_TEAM_NAMESPACE, name_key(name))), "team_name": display_name(name)}


def name_conflict(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(key in message for key in ("teams_pkey", "teams_team_name", "teams_unique_name")) and (
        getattr(exc, "code", "") == "23505" or "23505" in message or "duplicate key" in message
    )
