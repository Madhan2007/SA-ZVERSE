from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.core.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.core.authorization import (
    assert_authenticated,
    assert_legacy_auth_endpoint_enabled,
)
from app.core.rate_limit import MEMORY_HITS as _RATE_LIMIT_HITS, enforce_rate_limit
from app.core.supabase_auth import get_current_user as get_supabase_current_user
from app.core.config import Settings, get_settings
from app.models.auth import (
    AcceptanceRequest,
    AuthenticatedUserOut,
    LoginRequest,
    LoginResponse,
    ParticipantUsernameLoginRequest,
    ParticipantUsernameSignupRequest,
    PasswordResetRequest,
    SignupRequest,
    USERNAME_PATTERN,
)
from app.repositories.teammate_schema import (
    ParticipantUsernamesRepository,
    ProfilesRepository,
    UserRolesRepository,
)
from app.services.evaluation_logic import utc_now_iso
from app.services.supabase_client import (
    get_ephemeral_public_supabase_client,
    get_supabase_client,
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])


def _find_user_by_identifier(identifier: str) -> dict[str, Any] | None:
    supabase = get_supabase_client()
    cleaned = identifier.strip()

    by_email = (
        supabase.table("users")
        .select("*")
        .ilike("email", cleaned)
        .limit(1)
        .execute()
    )
    if by_email.data:
        return by_email.data[0]

    by_username = (
        supabase.table("users")
        .select("*")
        .ilike("username", cleaned)
        .limit(1)
        .execute()
    )
    if by_username.data:
        return by_username.data[0]

    return None


def _build_evaluator_profile(user: dict[str, Any]) -> dict[str, Any]:
    full_name = user.get("full_name") or user.get("username") or "Evaluator"
    parts = [part for part in full_name.split() if part]
    initials = "".join(p[0].upper() for p in parts[:2]) or "EV"
    return {
        "id": str(user["id"]),
        "name": full_name,
        "email": user["email"],
        "username": user.get("username") or user["email"],
        "role": "Technical Evaluator",
        "designation": "Faculty Evaluator · AI Systems",
        "organization": "SA-ZVERSE-AI Evaluation Panel",
        "initials": initials,
        "accessLevels": ["LEVEL_1", "LEVEL_2"],
        "permissions": {
            "canFinalizeLevel1": True,
            "canAdjustRankings": True,
            "canSubmitRankingsToAdmin": True,
            "canPublishOfficialResults": False,
        },
    }


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    """Shared login endpoint for participant, evaluator, and admin accounts."""
    assert_legacy_auth_endpoint_enabled(settings)
    user = _find_user_by_identifier(payload.username or "")
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )

    user_role = str(user.get("role", "")).lower()
    if payload.role and user_role != payload.role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The authenticated account role does not match the selected role.",
        )

    access_token = create_access_token(user, settings=settings)
    user_out = AuthenticatedUserOut(
        id=str(user["id"]),
        username=user.get("username") or user["email"],
        email=user["email"],
        full_name=user.get("full_name", ""),
        role=user_role,  # type: ignore[arg-type]
        accepted_terms=bool(user.get("accepted_terms", False)),
    )

    return LoginResponse(
        access_token=access_token,
        token_type="bearer",
        role=user_role,  # type: ignore[arg-type]
        user=user_out,
        evaluator=_build_evaluator_profile(user) if user_role == "evaluator" else None,
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup_participant(
    payload: SignupRequest,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create a new participant account."""
    assert_legacy_auth_endpoint_enabled(settings)
    supabase = get_supabase_client()
    email_lower = payload.email.lower()
    username_lower = payload.username.lower()

    existing_email = (
        supabase.table("users")
        .select("id")
        .ilike("email", email_lower)
        .limit(1)
        .execute()
    )
    if existing_email.data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    existing_username = (
        supabase.table("users")
        .select("id")
        .ilike("username", username_lower)
        .limit(1)
        .execute()
    )
    if existing_username.data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This username is already taken.",
        )

    inserted = (
        supabase.table("users")
        .insert(
            {
                "email": email_lower,
                "username": username_lower,
                "full_name": payload.full_name,
                "password_hash": hash_password(payload.password),
                "role": "participant",
                "accepted_terms": False,
            }
        )
        .execute()
    )
    rows = inserted.data or []
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not create participant account.",
        )

    created = rows[0]
    return {
        "message": "Participant account created successfully.",
        "user": {
            "id": str(created["id"]),
            "email": created["email"],
            "username": created.get("username") or created["email"],
            "full_name": created["full_name"],
            "role": created["role"],
            "accepted_terms": bool(created.get("accepted_terms", False)),
        },
    }


@router.post("/password-reset")
async def request_password_reset(
    payload: PasswordResetRequest,
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Accept participant password reset request without leaking account existence."""
    assert_legacy_auth_endpoint_enabled(settings)
    _ = _find_user_by_identifier(payload.username or "")
    return {
        "message": (
            "If an eligible participant account matches that identifier, "
            "password recovery instructions have been queued."
        )
    }


@router.post("/acceptance")
async def record_acceptance(
    payload: AcceptanceRequest,
    settings: Settings = Depends(get_settings),
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Persist brochure and event rules acceptance for the authenticated user."""
    user_id = assert_authenticated(current_user)
    supabase = get_supabase_client()

    if settings.auth_mode.lower() == "supabase":
        accepted_at = utc_now_iso()
        updated = ProfilesRepository(supabase).update_profile(
            user_id,
            {
                "accepted_terms": True,
                "accepted_at": accepted_at,
            },
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Authenticated user profile was not found.",
            )
        return {
            "accepted": True,
            "accepted_terms": bool(updated.get("accepted_terms", True)),
            "user_id": user_id,
            "brochure_version": payload.brochure_version,
            "rules_version": payload.rules_version,
            "accepted_at": str(updated.get("accepted_at") or accepted_at),
        }

    accepted_at = payload.accepted_at or utc_now_iso()

    supabase.table("users").update(
        {
            "accepted_terms": True,
            "accepted_at": accepted_at,
        }
    ).eq("id", user_id).execute()

    return {
        "accepted": True,
        "user_id": user_id,
        "brochure_version": payload.brochure_version,
        "rules_version": payload.rules_version,
        "accepted_at": accepted_at,
    }


@router.get("/supabase/me")
async def get_supabase_me(
    current_user: dict[str, Any] = Depends(get_supabase_current_user),
) -> dict[str, Any]:
    """
    Return the authenticated Supabase Auth user's profile and authoritative
    role(s) from `public.profiles` and `public.user_roles`.
    """
    return {
        "id": current_user["id"],
        "email": current_user["email"],
        "username": current_user["username"],
        "full_name": current_user["full_name"],
        "role": current_user["role"],
        "roles": current_user["roles"],
        "account_status": current_user.get("account_status"),
        "accepted_terms": bool(current_user.get("accepted_terms", False)),
        "accepted_at": current_user.get("accepted_at"),
        "auth_provider": "supabase",
    }


# Per-IP sliding-window rate limits (shared Redis if REDIS_URL is set, else memory).
_AVAILABILITY_WINDOW_SECONDS = 60.0
_AVAILABILITY_MAX_REQUESTS = 30
_SIGNUP_MAX_REQUESTS = 10
_LOGIN_MAX_REQUESTS = 15


def _enforce_rate_limit(
    request: Request,
    *,
    bucket: str,
    max_requests: int,
    window_seconds: float = 60.0,
    settings: Settings | None = None,
) -> None:
    effective_settings = settings or get_settings()
    enforce_rate_limit(
        request,
        settings=effective_settings,
        bucket=bucket,
        max_requests=max_requests,
        window_seconds=window_seconds,
    )


def _enforce_username_check_rate_limit(
    request: Request,
    settings: Settings | None = None,
) -> None:
    _enforce_rate_limit(
        request,
        settings=settings,
        bucket="username-availability",
        max_requests=_AVAILABILITY_MAX_REQUESTS,
        window_seconds=_AVAILABILITY_WINDOW_SECONDS,
    )


def _require_supabase_auth_mode(settings: Settings) -> None:
    if settings.auth_mode.lower() != "supabase":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Participant sign-in is temporarily unavailable. Please try again later.",
        )


def _extract_auth_user_email(auth_user: Any) -> str:
    if auth_user is None:
        return ""
    email = getattr(auth_user, "email", None)
    if not email and isinstance(auth_user, dict):
        email = auth_user.get("email")
    return str(email or "").strip().lower()


@router.get("/supabase/username-availability")
async def check_participant_username_availability(
    request: Request,
    username: str = Query(..., min_length=1, max_length=64),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Case-insensitive availability check for participant usernames.
    Returns ONLY `{ username, available }` — never exposes email or user_id.
    Rate-limited per client IP to deter enumeration/abuse.
    """
    _require_supabase_auth_mode(settings)
    _enforce_username_check_rate_limit(request, settings=settings)
    cleaned = username.strip()
    if not USERNAME_PATTERN.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Username must be 3–30 characters using letters, numbers, dots, underscores, or hyphens."
            ),
        )
    existing = ParticipantUsernamesRepository(get_supabase_client()).get_by_username_ci(
        cleaned
    )
    available = existing is None
    return {
        "username": cleaned,
        "available": available,
        "message": (
            "Username is available"
            if available
            else "Username is not available"
        ),
    }


@router.post("/supabase/participant-signup", status_code=status.HTTP_201_CREATED)
async def supabase_participant_signup(
    request: Request,
    payload: ParticipantUsernameSignupRequest,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Create a Supabase Auth participant account (preserving email verification)
    using an **ephemeral publishable-key client** (never mutating the shared
    service-role singleton), and reserve a unique case-insensitive username in
    `public.participant_usernames`. Never accepts or assigns Evaluator/Admin roles.
    """
    _require_supabase_auth_mode(settings)
    _enforce_rate_limit(
        request,
        settings=settings,
        bucket="participant-signup",
        max_requests=_SIGNUP_MAX_REQUESTS,
    )
    sb = get_supabase_client()
    username_repo = ParticipantUsernamesRepository(sb)

    # Pre-check case-insensitive uniqueness before allocating an Auth client or creating a user.
    if username_repo.get_by_username_ci(payload.username) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username is not available. Please choose a different username.",
        )

    # Use implicit flow for backend-initiated signup so confirmation emails do not
    # carry an orphaned server-side PKCE authorization code that the browser cannot exchange.
    auth_client = get_ephemeral_public_supabase_client(flow_type="implicit")
    email = str(payload.email).strip().lower()
    signup_options: dict[str, Any] = {
        "data": {
            "full_name": payload.full_name,
        }
    }
    callback_url = settings.effective_auth_callback_url
    if callback_url:
        signup_options["email_redirect_to"] = callback_url
    try:
        signup_resp = auth_client.auth.sign_up(
            {
                "email": email,
                "password": payload.password,
                "options": signup_options,
            }
        )
    except HTTPException:
        raise
    except Exception as exc:
        msg = str(exc)
        lower = msg.lower()
        if "already registered" in lower or "already exists" in lower:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email address is already registered.",
            ) from exc
        if "rate limit" in lower or "429" in lower:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Verification email rate limit reached. Please try again later.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not create the participant account.",
        ) from exc

    auth_user = getattr(signup_resp, "user", None)
    auth_session = getattr(signup_resp, "session", None)
    user_id = str(getattr(auth_user, "id", None) or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Account creation did not return a user identifier.",
        )

    try:
        created_username = username_repo.create(user_id, payload.username)
        if not created_username:
            raise RuntimeError("Username insert returned empty result.")
    except Exception as exc:
        # Roll back the newly created Auth user if username reservation collided.
        try:
            sb.auth.admin.delete_user(user_id)
        except Exception:
            pass
        err_code = str(getattr(exc, "code", "") or "")
        err_str = str(exc).lower()
        if err_code == "23505" or "duplicate" in err_str or "unique" in err_str:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username is not available. Please choose a different username.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not reserve participant username.",
        ) from exc

    # Best-effort populate profiles.full_name (existing trigger leaves it NULL).
    try:
        ProfilesRepository(sb).update_profile(user_id, {"full_name": payload.full_name})
    except Exception:
        pass

    return {
        "mode": "supabase",
        "username": payload.username,
        "needsEmailConfirmation": auth_session is None,
        "message": (
            "Account created. Please check your email to verify your account before signing in."
            if auth_session is None
            else "Account created successfully."
        ),
    }


@router.post("/supabase/participant-login")
async def supabase_participant_login(
    request: Request,
    payload: ParticipantUsernameLoginRequest,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """
    Secure participant login using **username + password only**.
    Resolves `LOWER(username)` -> `user_id` -> `email` strictly server-side
    using the service-role client, then authenticates via a **fresh ephemeral
    publishable-key client** (`sign_in_with_password`) so concurrent requests
    never overwrite each other or mutate the service-role singleton.
    """
    _require_supabase_auth_mode(settings)
    _enforce_rate_limit(
        request,
        settings=settings,
        bucket="participant-login",
        max_requests=_LOGIN_MAX_REQUESTS,
    )
    generic_401 = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid username or password.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    sb = get_supabase_client()
    mapping = ParticipantUsernamesRepository(sb).get_by_username_ci(payload.username)
    if not mapping or not mapping.get("user_id"):
        raise generic_401

    user_id = str(mapping["user_id"])
    # Enforce participant-only login on this endpoint (Evaluators/Admins use Email + Password).
    roles = UserRolesRepository(sb).get_roles_for_user(user_id)
    if "participant" not in roles:
        raise generic_401

    try:
        user_resp = sb.auth.admin.get_user_by_id(user_id)
        email = _extract_auth_user_email(getattr(user_resp, "user", None))
    except Exception as exc:
        raise generic_401 from exc
    if not email:
        raise generic_401

    auth_client = get_ephemeral_public_supabase_client()
    try:
        auth_resp = auth_client.auth.sign_in_with_password(
            {"email": email, "password": payload.password}
        )
    except Exception as exc:
        msg = str(exc).lower()
        if "email not confirmed" in msg:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Please verify your email address before signing in.",
            ) from exc
        raise generic_401 from exc

    session = getattr(auth_resp, "session", None)
    access_token = str(getattr(session, "access_token", None) or "").strip()
    refresh_token = str(getattr(session, "refresh_token", None) or "").strip()
    if not access_token:
        raise generic_401

    profile = ProfilesRepository(sb).get_by_id(user_id) or {}
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": getattr(session, "expires_in", None),
        "user": {
            "id": user_id,
            "username": str(mapping.get("username") or payload.username),
            "full_name": str(profile.get("full_name") or ""),
            "role": "participant",
            "roles": roles,
            "accepted_terms": bool(profile.get("accepted_terms", False)),
            "accepted_at": profile.get("accepted_at"),
        },
    }
