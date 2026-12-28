from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers import admin, auth, evaluator, participant

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "FastAPI + Supabase (PostgreSQL) backend for SA-ZVERSE-AI with JWT auth, "
        "Google Drive video link validation, and authenticated evaluator/admin playback."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Range"],
    expose_headers=["Accept-Ranges", "Content-Length", "Content-Range"],
)

app.include_router(auth.router)
app.include_router(participant.router)
app.include_router(evaluator.router)
app.include_router(admin.router)


@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    """Liveness endpoint for local verification and deployment probes."""
    return {"status": "ok", "service": settings.app_name}
