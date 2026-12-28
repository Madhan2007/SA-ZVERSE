from __future__ import annotations

import re
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

RoleLiteral = Literal["participant", "evaluator", "admin"]
STRONG_PASSWORD_PATTERN = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$")


class LoginRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    username: str | None = Field(
        default=None,
        validation_alias=AliasChoices("username", "identifier", "email"),
    )
    password: str = Field(min_length=1)
    role: RoleLiteral | None = None

    @model_validator(mode="after")
    def validate_username_present(self) -> "LoginRequest":
        if not self.username or not self.username.strip():
            raise ValueError("Provide a username, identifier, or email address.")
        self.username = self.username.strip()
        return self


class SignupRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    full_name: str = Field(
        min_length=1,
        validation_alias=AliasChoices("full_name", "fullName"),
    )
    email: EmailStr
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8)

    @field_validator("full_name", "username")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_strong_password(cls, value: str) -> str:
        if not STRONG_PASSWORD_PATTERN.match(value):
            raise ValueError(
                "Password must be at least 8 characters and include uppercase, "
                "lowercase, and a digit."
            )
        return value


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    username: str | None = Field(
        default=None,
        validation_alias=AliasChoices("username", "email", "identifier"),
    )

    @model_validator(mode="after")
    def validate_identifier(self) -> "PasswordResetRequest":
        if not self.username or not self.username.strip():
            raise ValueError("Provide your username or email address.")
        self.username = self.username.strip()
        return self


class AcceptanceRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    identity: dict | None = None
    brochure_version: str | None = Field(
        default=None,
        validation_alias=AliasChoices("brochure_version", "brochureVersion"),
    )
    rules_version: str | None = Field(
        default=None,
        validation_alias=AliasChoices("rules_version", "rulesVersion"),
    )
    accepted_at: str | None = Field(
        default=None,
        validation_alias=AliasChoices("accepted_at", "acceptedAt"),
    )


class AuthenticatedUserOut(BaseModel):
    id: str
    username: str
    email: str
    full_name: str
    role: RoleLiteral
    accepted_terms: bool = False


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: RoleLiteral
    user: AuthenticatedUserOut
    evaluator: dict | None = None


USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,30}$")


class ParticipantUsernameSignupRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    full_name: str = Field(
        min_length=1,
        max_length=120,
        validation_alias=AliasChoices("full_name", "fullName"),
    )
    username: str = Field(min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(min_length=8)

    @field_validator("full_name")
    @classmethod
    def strip_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name cannot be blank.")
        return cleaned

    @field_validator("username")
    @classmethod
    def validate_username_format(cls, value: str) -> str:
        cleaned = value.strip()
        if not USERNAME_PATTERN.fullmatch(cleaned):
            raise ValueError(
                "Username must be 3–30 characters using letters, numbers, dots, underscores, or hyphens."
            )
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_strong_password(cls, value: str) -> str:
        if not STRONG_PASSWORD_PATTERN.match(value):
            raise ValueError(
                "Password must be at least 8 characters and include uppercase, "
                "lowercase, and a digit."
            )
        return value


class ParticipantUsernameLoginRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1)

    @field_validator("username")
    @classmethod
    def strip_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Enter your username.")
        return cleaned
