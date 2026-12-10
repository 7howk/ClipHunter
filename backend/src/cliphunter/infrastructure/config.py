"""Environment-based settings for the foundation API."""

import tempfile
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = Field(default="0.0.0.0", min_length=1)
    app_port: int = Field(default=8000, ge=1, le=65535)
    database_url: SecretStr | None = None
    s3_endpoint_url: str | None = None
    s3_public_endpoint_url: str | None = None
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_bucket: str = Field(
        default="cliphunter", min_length=3, max_length=63, pattern=r"^[a-z0-9][a-z0-9.-]*[a-z0-9]$"
    )
    s3_region: str = Field(default="us-east-1", min_length=1)
    s3_transfer_timeout_seconds: float = Field(default=300, gt=0, allow_inf_nan=False)
    max_upload_size_mb: int = Field(default=20480, ge=1, le=204800)
    max_video_duration_seconds: float = Field(default=43200, gt=0, allow_inf_nan=False)
    upload_temp_dir: Path = Path(tempfile.gettempdir()) / "cliphunter-uploads"
    upload_disk_reserve_mb: int = Field(default=64, ge=0)
    max_concurrent_uploads: int = Field(default=2, ge=1, le=32)
    upload_timeout_seconds: float = Field(default=14400, gt=0, allow_inf_nan=False)
    ffprobe_timeout_seconds: float = Field(default=20, gt=0, allow_inf_nan=False)
    highlight_min_score: int = Field(default=60, ge=0, le=100)
    processing_timeout_seconds: float = Field(default=21600, gt=0, allow_inf_nan=False)
    clip_timeout_seconds: float = Field(default=600, gt=0, allow_inf_nan=False)
    import_timeout_seconds: float = Field(default=14400, gt=0, allow_inf_nan=False)
    session_ttl_days: int = Field(default=30, ge=1, le=365)
    session_cookie_secure: bool = False
    worker_processing_concurrency: int = Field(default=2, ge=1, le=16)
    worker_import_concurrency: int = Field(default=2, ge=1, le=16)
    worker_clip_concurrency: int = Field(default=3, ge=1, le=16)
    transcription_concurrency: int = Field(default=3, ge=1, le=16)
    ranking_concurrency: int = Field(default=2, ge=1, le=16)
    # H.264 + AAC first: browsers play it in the preview player. Others are fallbacks.
    ytdlp_format: str = Field(
        default=(
            "bv*[vcodec^=avc1][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]"
            "/bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b"
        ),
        min_length=1,
    )
    ytdlp_cookies_file: Path | None = None
    ytdlp_concurrent_fragments: int = Field(default=8, ge=1, le=32)
    groq_api_key: SecretStr | None = None
    groq_stt_model: str = Field(default="whisper-large-v3-turbo", min_length=1)
    groq_llm_model: str = Field(default="openai/gpt-oss-120b", min_length=1)
    # Comma-separated models tried in order once the primary model's quota is spent.
    groq_stt_fallback_models: str = "whisper-large-v3"
    groq_llm_fallback_models: str = "openai/gpt-oss-20b"
    # Optional OpenAI-compatible provider for ranking; empty means Groq with GROQ_API_KEY.
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_reasoning_effort: str = "low"
    # Start ranking batches on the primary and fallback models in turn (parallel quotas).
    ranking_spread_models: bool = True
    groq_timeout_seconds: float = Field(default=60, gt=0, allow_inf_nan=False)

    @field_validator("llm_base_url", mode="before")
    @classmethod
    def validate_llm_base_url(cls, value: str | None) -> str | None:
        if not value:
            return None
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("LLM_BASE_URL должен быть HTTPS-адресом без учётных данных")
        return value.rstrip("/") + "/"

    @field_validator("ytdlp_cookies_file", mode="before")
    @classmethod
    def empty_path_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("groq_stt_model", "groq_llm_model", "ytdlp_format", mode="before")
    @classmethod
    def default_empty_model(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, str) and info.field_name is not None:
            return value.strip() or cls.model_fields[info.field_name].default
        return value

    @field_validator("s3_endpoint_url", "s3_public_endpoint_url", mode="before")
    @classmethod
    def validate_s3_endpoint(cls, value: str | None) -> str | None:
        if not value:
            return None
        parts = urlsplit(value)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
            or parts.path not in ("", "/")
        ):
            raise ValueError("Адрес S3 должен быть HTTP(S)-адресом без секретов и параметров")
        return value.rstrip("/")

    @model_validator(mode="after")
    def validate_storage_credentials(self) -> Self:
        if self.s3_endpoint_url and not (
            self.s3_access_key
            and self.s3_access_key.get_secret_value()
            and self.s3_secret_key
            and self.s3_secret_key.get_secret_value()
        ):
            raise ValueError("Для S3 требуются S3_ACCESS_KEY и S3_SECRET_KEY")
        if self.llm_base_url and not (self.llm_api_key and self.llm_api_key.get_secret_value()):
            raise ValueError("Для LLM_BASE_URL требуется LLM_API_KEY")
        return self

    @staticmethod
    def model_list(value: str) -> list[str]:
        return [item.strip() for item in value.split(",") if item.strip()]

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            try:
                url = make_url(value.get_secret_value())
                if url.drivername != "postgresql+asyncpg" or not url.database:
                    raise ValueError
            except Exception:
                raise ValueError(
                    "DATABASE_URL must use postgresql+asyncpg and name a database"
                ) from None
        return value
