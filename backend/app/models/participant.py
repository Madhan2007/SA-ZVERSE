from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.services.drive_service import (
    extract_google_drive_file_id,
    extract_google_drive_folder_id,
)
from app.services.team_membership import (
    MAX_ADDITIONAL_TEAM_MEMBERS,
    MAX_TEAM_SIZE,
    validate_no_duplicate_team_emails,
    validate_team_size_inputs,
)


class TeamMemberInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(
        min_length=1,
        validation_alias=AliasChoices("name", "fullName", "full_name"),
    )
    email: EmailStr = Field(
        validation_alias=AliasChoices("email", "emailAddress", "email_address"),
    )
    phone: str = Field(
        default="",
        validation_alias=AliasChoices("phone", "phoneNumber", "phone_number"),
    )

    @field_validator("name", "phone")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class TeamInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    team_name: str = Field(
        min_length=1,
        validation_alias=AliasChoices("team_name", "teamName", "name"),
    )
    team_size: int = Field(
        default=1,
        ge=1,
        le=MAX_TEAM_SIZE,
        validation_alias=AliasChoices("team_size", "teamSize"),
    )
    college_name: str = Field(
        default="",
        validation_alias=AliasChoices("college_name", "collegeName", "college"),
    )
    department: str = Field(
        default="",
        validation_alias=AliasChoices("department", "departmentName", "department_name"),
    )
    leader_name: str = Field(
        min_length=1,
        validation_alias=AliasChoices("leader_name", "leaderName"),
    )
    leader_email: EmailStr = Field(
        validation_alias=AliasChoices("leader_email", "leaderEmail"),
    )
    leader_phone: str = Field(
        default="",
        validation_alias=AliasChoices("leader_phone", "leaderPhone"),
    )
    members: list[TeamMemberInput] = Field(
        default_factory=list,
        max_length=MAX_ADDITIONAL_TEAM_MEMBERS,
    )

    @field_validator("team_name", "college_name", "department", "leader_name", "leader_phone")
    @classmethod
    def strip_fields(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_team_size_and_members(self) -> TeamInput:
        validate_team_size_inputs(
            team_size=self.team_size,
            additional_members_count=len(self.members),
        )
        validate_no_duplicate_team_emails(
            leader_email=str(self.leader_email),
            member_emails=[str(member.email) for member in self.members],
        )
        return self


class ProjectInput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    project_title: str = Field(
        min_length=1,
        validation_alias=AliasChoices("project_title", "projectTitle", "title"),
    )
    domain: str = Field(
        min_length=1,
        validation_alias=AliasChoices("domain", "domain_id", "domainId", "selectedDomain"),
    )
    problem_statement: str = Field(
        min_length=1,
        validation_alias=AliasChoices("problem_statement", "problemStatement"),
    )
    objectives: str = Field(
        default="",
        validation_alias=AliasChoices("objectives", "projectObjectives", "project_objectives"),
    )
    technologies: str = Field(
        default="",
        validation_alias=AliasChoices(
            "technologies",
            "tools",
            "technologiesAndTools",
            "technologies_and_tools",
        ),
    )
    github_url: str = Field(
        default="",
        validation_alias=AliasChoices("github_url", "githubUrl", "repositoryUrl", "repository_url"),
    )
    website_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "website_url",
            "websiteUrl",
            "application_website_url",
            "applicationWebsiteUrl",
            "live_url",
            "liveUrl",
        ),
    )
    demo_video_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("demo_video_url", "demoVideoUrl"),
    )
    drive_folder_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "drive_folder_url",
            "driveFolderUrl",
            "folder_url",
            "folderUrl",
        ),
    )
    architecture_image: Any = Field(
        default=None,
        validation_alias=AliasChoices("architecture_image", "architectureImage"),
    )
    documentation: Any = Field(default=None)
    supporting_files: Any = Field(
        default=None,
        validation_alias=AliasChoices("supporting_files", "supportingFiles"),
    )

    @field_validator(
        "project_title",
        "domain",
        "problem_statement",
        "objectives",
        "technologies",
        "github_url",
    )
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("website_url")
    @classmethod
    def validate_website_url(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        cleaned = str(value).strip()
        parsed = urlparse(cleaned)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Enter a valid HTTP or HTTPS application website URL.")
        return cleaned

    @field_validator("demo_video_url")
    @classmethod
    def validate_drive_url(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        cleaned = str(value).strip()
        extract_google_drive_file_id(cleaned)
        return cleaned

    @field_validator("drive_folder_url")
    @classmethod
    def validate_drive_folder_url(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        cleaned = str(value).strip()
        extract_google_drive_folder_id(cleaned)
        return cleaned


class RegistrationRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    team: TeamInput
    project: ProjectInput


class DriveFolderSubmissionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    folder_url: str = Field(
        min_length=1,
        validation_alias=AliasChoices(
            "folder_url",
            "folderUrl",
            "drive_folder_url",
            "driveFolderUrl",
        ),
    )
    team_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("team_id", "teamId"),
    )

    @field_validator("folder_url")
    @classmethod
    def validate_folder_url(cls, value: str) -> str:
        cleaned = value.strip()
        extract_google_drive_folder_id(cleaned)
        return cleaned


class DemoVideoSubmissionRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    demo_video_url: str = Field(
        min_length=1,
        validation_alias=AliasChoices(
            "demo_video_url",
            "demoVideoUrl",
            "video_url",
            "videoUrl",
        ),
    )
    team_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("team_id", "teamId"),
    )

    @field_validator("demo_video_url")
    @classmethod
    def validate_demo_video_url(cls, value: str) -> str:
        cleaned = value.strip()
        extract_google_drive_file_id(cleaned)
        return cleaned


class TeamJoinRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    invitation_id: str = Field(
        min_length=1,
        validation_alias=AliasChoices("invitation_id", "invitationId"),
    )

    @field_validator("invitation_id")
    @classmethod
    def strip_invitation_id(cls, value: str) -> str:
        return value.strip()
