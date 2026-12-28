"""Hardened sliding-window rate limiter for SA-ZVERSE-AI auth endpoints.

Security guarantees:
- Production/staging NEVER silently downgrade to process-local rate limiting:
  - Missing ``REDIS_URL`` fails closed with HTTP 503 unless
    ``ALLOW_IN_MEMORY_RATE_LIMIT=true`` is explicitly set (single-worker only).
  - Configured ``REDIS_URL`` that is unreachable or errors ALWAYS fails closed
    with HTTP 503 in production/staging (never falls back to process-local memory).
- Atomic Redis Lua script checks and records in one round-trip, and ONLY adds
  an entry when the request is allowed (blocked requests do not extend their
  own lockout window).
- Initialization retry uses a monotonic backoff window so outages recover
  automatically without hammering connection setup on every request.
- Process-local memory limiter (used in dev/test or explicit single-worker mode)
  bounds dictionary size by pruning expired entries and evicting oldest keys.
- Client IP resolution NEVER trusts arbitrary ``X-Forwarded-For`` headers; it
  parses the rightmost untrusted hop ONLY when ``request.client.host`` matches
  an explicitly configured ``TRUSTED_PROXY_IPS`` entry.
"""

from __future__ import annotations

import ipaddress
import logging
import threading
import time
from typing import Any

from fastapi import HTTPException, Request, status

from app.core.config import Settings

logger = logging.getLogger(__name__)

_STRICT_ENVS = {"production", "prod", "staging"}
_REDIS_RETRY_BACKOFF_SECONDS = 5.0
_MAX_MEMORY_KEYS = 10_000

_MEMORY_LOCK = threading.Lock()
MEMORY_HITS: dict[tuple[str, str], list[float]] = {}

_REDIS_LOCK = threading.Lock()
_REDIS_CLIENT: Any = None
_REDIS_URL_INITIALIZED: str | None = None
_REDIS_NEXT_RETRY_AT: float = 0.0
_LUA_SCRIPT_OBJ: Any = None
_PROD_WARNED = False

# Atomic sliding-window check-and-add:
# KEYS[1] = sorted-set key
# ARGV[1] = now_ms
# ARGV[2] = cutoff_ms
# ARGV[3] = max_requests
# ARGV[4] = member
# ARGV[5] = ttl_seconds
# Returns 1 if allowed (entry recorded), 0 if rate-limited (entry NOT recorded).
_SLIDING_WINDOW_LUA = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, tonumber(ARGV[2]))
local current = redis.call('ZCARD', KEYS[1])
if current >= tonumber(ARGV[3]) then
    return 0
end
redis.call('ZADD', KEYS[1], tonumber(ARGV[1]), ARGV[4])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[5]))
return 1
"""


def reset_rate_limiter_state() -> None:
    """Clear in-memory counters and cached Redis state (intended for tests)."""
    global _REDIS_CLIENT, _REDIS_URL_INITIALIZED, _REDIS_NEXT_RETRY_AT, _LUA_SCRIPT_OBJ, _PROD_WARNED
    with _MEMORY_LOCK:
        MEMORY_HITS.clear()
    with _REDIS_LOCK:
        _REDIS_CLIENT = None
        _REDIS_URL_INITIALIZED = None
        _REDIS_NEXT_RETRY_AT = 0.0
        _LUA_SCRIPT_OBJ = None
        _PROD_WARNED = False


def reset_memory_hits() -> None:
    """Clear all in-memory rate-limit counters (intended for tests)."""
    with _MEMORY_LOCK:
        MEMORY_HITS.clear()


def _is_strict_env(settings: Settings) -> bool:
    env = (getattr(settings, "environment", "") or "").strip().lower()
    return env in _STRICT_ENVS


def _raise_unavailable(detail: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=detail,
    )


def _get_redis_client(settings: Settings) -> Any:
    global _REDIS_CLIENT, _REDIS_URL_INITIALIZED, _REDIS_NEXT_RETRY_AT, _LUA_SCRIPT_OBJ

    redis_url = (getattr(settings, "redis_url", "") or "").strip()
    if not redis_url:
        return None

    now = time.monotonic()
    with _REDIS_LOCK:
        if _REDIS_URL_INITIALIZED == redis_url and _REDIS_CLIENT is not None:
            return _REDIS_CLIENT
        if _REDIS_URL_INITIALIZED == redis_url and now < _REDIS_NEXT_RETRY_AT:
            return None

        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(
                redis_url,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
                decode_responses=True,
            )
            _REDIS_CLIENT = client
            _REDIS_URL_INITIALIZED = redis_url
            _REDIS_NEXT_RETRY_AT = 0.0
            _LUA_SCRIPT_OBJ = None
            return client
        except Exception as exc:
            logger.warning(
                "Could not initialize Redis rate limiter (%s); retrying after %.1fs.",
                type(exc).__name__,
                _REDIS_RETRY_BACKOFF_SECONDS,
            )
            _REDIS_CLIENT = None
            _REDIS_URL_INITIALIZED = redis_url
            _REDIS_NEXT_RETRY_AT = now + _REDIS_RETRY_BACKOFF_SECONDS
            _LUA_SCRIPT_OBJ = None
            return None


def _check_redis_limit(
    client: Any,
    *,
    bucket: str,
    client_ip: str,
    max_requests: int,
    window_seconds: float,
) -> bool | None:
    """Return True if allowed, False if limit exceeded, or None on Redis error."""
    global _LUA_SCRIPT_OBJ
    key = f"sazverse:rl:{bucket}:{client_ip}"
    now_ms = int(time.time() * 1000)
    cutoff_ms = now_ms - int(window_seconds * 1000)
    member = f"{now_ms}-{time.monotonic_ns()}"
    ttl_seconds = max(1, int(window_seconds) + 1)
    try:
        if hasattr(client, "eval"):
            result = client.eval(
                _SLIDING_WINDOW_LUA,
                1,
                key,
                str(now_ms),
                str(cutoff_ms),
                str(max_requests),
                member,
                str(ttl_seconds),
            )
            return bool(int(result) == 1)
        if hasattr(client, "register_script"):
            with _REDIS_LOCK:
                if _LUA_SCRIPT_OBJ is None:
                    _LUA_SCRIPT_OBJ = client.register_script(_SLIDING_WINDOW_LUA)
                script = _LUA_SCRIPT_OBJ
            result = script(
                keys=[key],
                args=[
                    str(now_ms),
                    str(cutoff_ms),
                    str(max_requests),
                    member,
                    str(ttl_seconds),
                ],
            )
            return bool(int(result) == 1)
        # Should never happen with redis-py, fail safely as unavailable
        return None
    except Exception as exc:
        logger.warning(
            "Redis rate limiter operation failed (%s).",
            type(exc).__name__,
        )
        return None


def _prune_memory_hits(now: float, window_seconds: float) -> None:
    """Remove expired entries and cap dictionary size to prevent unbounded growth."""
    cutoff = now - window_seconds
    expired_keys = [
        k for k, timestamps in MEMORY_HITS.items() if not timestamps or timestamps[-1] <= cutoff
    ]
    for k in expired_keys:
        MEMORY_HITS.pop(k, None)
    if len(MEMORY_HITS) >= _MAX_MEMORY_KEYS:
        # Evict oldest keys deterministically until under the cap.
        ordered = sorted(
            MEMORY_HITS.items(),
            key=lambda item: item[1][-1] if item[1] else 0.0,
        )
        overflow = len(MEMORY_HITS) - _MAX_MEMORY_KEYS + 1
        for k, _ in ordered[:overflow]:
            MEMORY_HITS.pop(k, None)


def _check_memory_limit(
    *,
    bucket: str,
    client_ip: str,
    max_requests: int,
    window_seconds: float,
) -> bool:
    key = (bucket, client_ip)
    now = time.monotonic()
    cutoff = now - window_seconds
    with _MEMORY_LOCK:
        if len(MEMORY_HITS) >= _MAX_MEMORY_KEYS and key not in MEMORY_HITS:
            _prune_memory_hits(now, window_seconds)
        hits = [t for t in MEMORY_HITS.get(key, []) if t > cutoff]
        if len(hits) >= max_requests:
            MEMORY_HITS[key] = hits
            return False
        hits.append(now)
        MEMORY_HITS[key] = hits
        return True


def _parse_trusted_networks(
    raw: str,
) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in (raw or "").split(","):
        cleaned = entry.strip()
        if not cleaned:
            continue
        try:
            nets.append(ipaddress.ip_network(cleaned, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXY_IPS entry.")
    return nets


def _is_trusted_ip(
    ip_str: str,
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def _resolve_client_ip(request: Request, settings: Settings | None = None) -> str:
    """Resolve client IP safely without trusting arbitrary X-Forwarded-For headers."""
    peer_ip = (request.client.host if request.client else "") or "unknown"
    trusted_raw = getattr(settings, "trusted_proxy_ips", "") if settings else ""
    trusted_nets = _parse_trusted_networks(trusted_raw)
    if not trusted_nets or not _is_trusted_ip(peer_ip, trusted_nets):
        return peer_ip

    headers = getattr(request, "headers", None)
    xff = headers.get("x-forwarded-for", "") if headers else ""
    if not xff:
        return peer_ip

    # Walk right-to-left: pick the first hop that is NOT a trusted proxy.
    candidates = [part.strip() for part in xff.split(",") if part.strip()]
    for hop in reversed(candidates):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return peer_ip
        if not _is_trusted_ip(hop, trusted_nets):
            return hop
    return peer_ip


def enforce_rate_limit(
    request: Request,
    *,
    settings: Settings,
    bucket: str,
    max_requests: int,
    window_seconds: float = 60.0,
) -> None:
    """Enforce a per-IP sliding-window rate limit.

    In ``production``/``staging``:
    - Missing ``REDIS_URL`` fails closed (HTTP 503) unless
      ``ALLOW_IN_MEMORY_RATE_LIMIT=true`` is explicitly configured.
    - Configured ``REDIS_URL`` that fails or is unreachable ALWAYS fails closed
      (HTTP 503) rather than silently downgrading to process-local memory.
    """
    global _PROD_WARNED
    strict = _is_strict_env(settings)
    redis_url = (getattr(settings, "redis_url", "") or "").strip()
    allow_memory = bool(getattr(settings, "allow_in_memory_rate_limit", False))
    client_ip = _resolve_client_ip(request, settings)

    if redis_url:
        redis_client = _get_redis_client(settings)
        allowed: bool | None = None
        if redis_client is not None:
            allowed = _check_redis_limit(
                redis_client,
                bucket=bucket,
                client_ip=client_ip,
                max_requests=max_requests,
                window_seconds=window_seconds,
            )
        if allowed is None:
            if strict:
                _raise_unavailable(
                    "Authentication rate limiting service is temporarily unavailable. "
                    "Please try again shortly."
                )
            allowed = _check_memory_limit(
                bucket=bucket,
                client_ip=client_ip,
                max_requests=max_requests,
                window_seconds=window_seconds,
            )
    else:
        if strict and not allow_memory:
            _raise_unavailable(
                "Authentication rate limiting is not configured for production. "
                "Set REDIS_URL (or ALLOW_IN_MEMORY_RATE_LIMIT=true for single-worker only)."
            )
        if strict and allow_memory and not _PROD_WARNED:
            logger.warning(
                "ALLOW_IN_MEMORY_RATE_LIMIT=true is active in %s; do NOT run multiple workers.",
                getattr(settings, "environment", ""),
            )
            _PROD_WARNED = True
        allowed = _check_memory_limit(
            bucket=bucket,
            client_ip=client_ip,
            max_requests=max_requests,
            window_seconds=window_seconds,
        )

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait a moment and try again.",
        )
