from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminDashboardResponse(BaseModel):
    overview: dict[str, Any]
    teams: list[dict[str, Any]]
    evaluations: list[dict[str, Any]]
    rankings: list[dict[str, Any]]
    evaluator: dict[str, Any]
    ranking: dict[str, Any]
    settings: dict[str, Any]
    permissions: dict[str, bool]
    correctionRequests: list[dict[str, Any]] | None = None


class CorrectionApprovalPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    approved: bool
    note: str = Field(default="", max_length=2000)


class HackathonRegistrationStatusPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    status: Literal["draft", "registration_open", "registration_closed"]


class EvaluatorAccessStatusPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    status: Literal["active", "disabled"]


class RankingApprovePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    hackathon_id: str = Field(..., alias="hackathonId", min_length=1, max_length=128)
    note: str = Field(default="", max_length=2000)


class RankingRejectPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    hackathon_id: str = Field(..., alias="hackathonId", min_length=1, max_length=128)
    reason: str = Field(..., min_length=1, max_length=2000)


class RankingPublishPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    hackathon_id: str = Field(..., alias="hackathonId", min_length=1, max_length=128)
    note: str = Field(default="", max_length=2000)


class AdminDomainCreatePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)


class AdminAnnouncementCreatePayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    title: str = Field(..., min_length=2, max_length=180)
    message: str = Field(..., min_length=2, max_length=4000)
    target_audience: Literal["all", "participants", "evaluators", "admins"] = Field(
        default="all", alias="targetAudience"
    )
    announcement_status: Literal["draft", "published"] = Field(
        default="published", alias="status"
    )
