"""
Centralized SA-ZVERSE-AI team-size rules and in-process concurrency guards.

Business rule (strict):
- Maximum team size is 2 participants, INCLUDING the team leader.
- Allowed: 1 leader (solo), OR 1 leader + 1 member (2 participants total).
- Forbidden: more than 2 participants per team.

Concurrency note:
- The keyed locks below prevent race conditions across concurrent threads and
  coroutines inside a single FastAPI worker process (e.g., simultaneous HTTP
  requests hitting the same server instance).
- Across multiple workers/containers or direct Supabase client writes, database-
  level atomicity MUST also be enforced via PostgreSQL row locking + trigger /
  RPC. See `app/repositories/draft_team_size_limit.sql` (DRAFT — do not execute
  on the live Supabase database without teammate approval).
"""

from __future__ import annotations

import threading
from collections.abc import Generator, Iterable
from contextlib import contextmanager

MAX_TEAM_SIZE = 2
MAX_ADDITIONAL_TEAM_MEMBERS = MAX_TEAM_SIZE - 1

TEAM_SIZE_ERROR_MESSAGE = (
    "Maximum team size is 2 participants, including the team leader "
    "(1 leader, or 1 leader + 1 member)."
)
TEAM_FULL_ERROR_MESSAGE = (
    "Team size limit reached. This team already has the maximum of 2 participants "
    "(1 leader + 1 member)."
)


class TeamSizeLimitError(ValueError):
    """Raised when a team creation, member add, join, or invitation would exceed max size."""


class _KeyedLockRegistry:
    """Thread-safe refcounted keyed locks so idle keys do not leak memory."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._entries: dict[str, tuple[threading.RLock, int]] = {}

    @contextmanager
    def acquire(self, key: str) -> Generator[None, None, None]:
        normalized = str(key or "").strip()
        if not normalized:
            raise ValueError("Lock key must be non-empty.")

        with self._guard:
            lock, refcount = self._entries.get(normalized, (threading.RLock(), 0))
            self._entries[normalized] = (lock, refcount + 1)

        lock.acquire()
        try:
            yield
        finally:
            lock.release()
            with self._guard:
                current_lock, current_count = self._entries[normalized]
                if current_count <= 1:
                    del self._entries[normalized]
                else:
                    self._entries[normalized] = (current_lock, current_count - 1)


_team_locks = _KeyedLockRegistry()
_leader_locks = _KeyedLockRegistry()
_invitation_locks = _KeyedLockRegistry()


def team_mutation_lock(team_id: str):
    """Serialize team-membership mutations for a single team inside this worker."""
    return _team_locks.acquire(team_id)


def leader_registration_lock(leader_id: str):
    """Serialize team registrations initiated by the same authenticated leader."""
    return _leader_locks.acquire(leader_id)


def invitation_mutation_lock(invitation_id: str):
    """Serialize concurrent accept attempts for the same team invitation."""
    return _invitation_locks.acquire(invitation_id)


def validate_team_size_inputs(
    *,
    team_size: int | None,
    additional_members_count: int,
) -> int:
    """
    Validate team size declaration against additional member entries.
    Returns the authoritative total participant count (1 or 2).
    """
    if additional_members_count < 0:
        raise TeamSizeLimitError("Additional member count cannot be negative.")
    if additional_members_count > MAX_ADDITIONAL_TEAM_MEMBERS:
        raise TeamSizeLimitError(TEAM_SIZE_ERROR_MESSAGE)

    authoritative_total = 1 + additional_members_count
    if authoritative_total > MAX_TEAM_SIZE:
        raise TeamSizeLimitError(TEAM_SIZE_ERROR_MESSAGE)

    if team_size is not None:
        if team_size < 1 or team_size > MAX_TEAM_SIZE:
            raise TeamSizeLimitError(TEAM_SIZE_ERROR_MESSAGE)
        if team_size != authoritative_total:
            raise TeamSizeLimitError(
                f"Team size ({team_size}) must match 1 leader plus "
                f"{additional_members_count} additional member(s) "
                f"(expected {authoritative_total}). {TEAM_SIZE_ERROR_MESSAGE}"
            )

    return authoritative_total


def validate_no_duplicate_team_emails(
    *,
    leader_email: str,
    member_emails: Iterable[str],
) -> None:
    """Prevent registering the leader as their own member or duplicating emails."""
    seen: set[str] = set()
    normalized_leader = str(leader_email or "").strip().lower()
    if normalized_leader:
        seen.add(normalized_leader)

    for raw_email in member_emails:
        cleaned = str(raw_email or "").strip().lower()
        if not cleaned:
            continue
        if cleaned == normalized_leader:
            raise TeamSizeLimitError(
                "The team leader is already counted in the team and cannot be added again as a member."
            )
        if cleaned in seen:
            raise TeamSizeLimitError(f"Duplicate team member email address: {cleaned}.")
        seen.add(cleaned)
