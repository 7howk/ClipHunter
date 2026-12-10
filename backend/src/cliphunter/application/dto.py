"""Validated inputs and outputs at the application boundary."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cliphunter.domain.entities import ClipStatus, ProcessingStage, VideoStatus


class TitleInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Название не должно быть пустым")
        return value


class CreateVideoInput(TitleInput):
    pass


class ProjectInput(TitleInput):
    pass


class ImportVideoInput(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    title: str | None = Field(default=None, max_length=200)

    @field_validator("url")
    @classmethod
    def strip_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Ссылка не должна быть пустой")
        return value

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class UserSettings(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    min_score: int = Field(ge=0, le=100)


class ChangePasswordInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    created_at: datetime


class ProjectOutput(BaseModel):
    id: UUID
    title: str
    video_count: int
    created_at: datetime
    updated_at: datetime


class ProjectPage(BaseModel):
    items: list[ProjectOutput]
    total: int
    limit: int
    offset: int


class VideoOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    title: str
    source_url: str | None
    original_filename: str | None
    file_size: int | None
    duration: float | None
    status: VideoStatus
    created_at: datetime
    updated_at: datetime


class VideoPage(BaseModel):
    items: list[VideoOutput]
    total: int
    limit: int
    offset: int


class VideoStatusOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: VideoStatus
    updated_at: datetime
    stage: ProcessingStage | None = None
    error: str | None = None


class HighlightOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    start_time: float
    end_time: float
    score: int = Field(ge=0, le=100)
    category: str
    title: str
    description: str
    reason: str


class HighlightList(BaseModel):
    items: list[HighlightOutput]
    min_score: int


class ClipOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    highlight_id: UUID
    status: ClipStatus
    created_at: datetime


class VideoSource(BaseModel):
    url: str
    expires_at: datetime
    content_type: str


class ClipDownload(BaseModel):
    url: str
    expires_at: datetime
