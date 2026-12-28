from __future__ import annotations

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class EvaluationPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    scores: dict[str, float | int | None] = Field(default_factory=dict)
    comments: str = Field(default="")
    totalMarks: float | None = None
    maxMarks: float | None = None
    rubricStatus: str | None = None


class CorrectionRequestPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    reason: str = Field(min_length=10, max_length=2000)


class AdjustRankPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    updatedRank: int = Field(
        ge=1,
        validation_alias=AliasChoices("updatedRank", "updated_rank"),
    )
    reason: str = Field(min_length=10, max_length=2000)


class SubmitRankingsPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    note: str = Field(default="", max_length=2000)
