"""SQLAlchemy 2.0 mappings; domain entities do not inherit ORM classes."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class UserModel(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("username ~ '^[A-Za-z0-9_.-]{3,32}$'", name="username"),
        CheckConstraint("min_score BETWEEN 0 AND 100", name="min_score"),
        Index("uq_users_username_lower", text("lower(username)"), unique=True),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    username: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(255))
    min_score: Mapped[int] = mapped_column(Integer, server_default="60")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserSessionModel(Base):
    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )


class ProjectModel(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name="title"),
        Index("ix_projects_owner_created", "owner_id", "created_at", "id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VideoModel(Base):
    __tablename__ = "videos"
    __table_args__ = (
        CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name="title"),
        CheckConstraint(
            "status IN ('created','importing','import_failed','uploaded','processing',"
            "'completed','no_highlights','failed')",
            name="status",
        ),
        CheckConstraint("file_size IS NULL OR file_size > 0", name="file_size"),
        CheckConstraint(
            "duration IS NULL OR (duration > 0 AND duration < 'Infinity'::float8)", name="duration"
        ),
        CheckConstraint(
            (
                "(original_filename IS NULL AND storage_key IS NULL "
                "AND file_size IS NULL AND duration IS NULL) OR "
                "(original_filename IS NOT NULL AND storage_key IS NOT NULL "
                "AND file_size IS NOT NULL AND duration IS NOT NULL)"
            ),
            name="media_metadata",
        ),
        CheckConstraint(
            "status IN ('created','importing','import_failed') OR storage_key IS NOT NULL",
            name="status_media",
        ),
        CheckConstraint(
            "status NOT IN ('importing','import_failed') OR source_url IS NOT NULL",
            name="import_source",
        ),
        CheckConstraint(
            "stage IS NULL OR stage IN "
            "('downloading','extracting_audio','transcribing','analyzing')",
            name="processing_stage",
        ),
        Index("ix_videos_project_created", "project_id", "created_at", "id"),
        Index(
            "ix_videos_import_queue",
            "updated_at",
            "id",
            postgresql_where=text("status = 'importing'"),
        ),
        Index(
            "ix_videos_processing_queue",
            "updated_at",
            "id",
            postgresql_where=text("status = 'processing'"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(2048))
    original_filename: Mapped[str | None] = mapped_column(String(255))
    storage_key: Mapped[str | None] = mapped_column(String(1024), unique=True)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    duration: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32), index=True)
    stage: Mapped[str | None] = mapped_column(String(32))
    error: Mapped[str | None] = mapped_column(Text)
    processing_lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    processing_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TranscriptSegmentModel(Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        CheckConstraint(
            "start_time >= 0 AND end_time > start_time AND end_time < 'Infinity'::float8",
            name="interval",
        ),
        CheckConstraint("length(trim(text)) > 0", name="text"),
        Index("ix_transcript_segments_video_start", "video_id", "start_time"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    video_id: Mapped[UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)


class HighlightModel(Base):
    __tablename__ = "highlights"
    __table_args__ = (
        UniqueConstraint("id", "video_id", name="uq_highlights_id_video_id"),
        CheckConstraint(
            "start_time >= 0 AND end_time > start_time AND end_time < 'Infinity'::float8",
            name="interval",
        ),
        CheckConstraint("score BETWEEN 0 AND 100", name="score"),
        CheckConstraint("length(trim(category)) > 0 AND length(trim(title)) > 0", name="labels"),
        Index("ix_highlights_video_score", "video_id", "score"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    video_id: Mapped[UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    start_time: Mapped[float] = mapped_column(Float)
    end_time: Mapped[float] = mapped_column(Float)
    score: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)


class GeneratedClipModel(Base):
    __tablename__ = "generated_clips"
    __table_args__ = (
        ForeignKeyConstraint(
            ["highlight_id", "video_id"],
            ["highlights.id", "highlights.video_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("status IN ('pending','processing','completed','failed')", name="status"),
        CheckConstraint(
            "status != 'completed' OR storage_key IS NOT NULL", name="completed_storage"
        ),
        Index("ix_generated_clips_video_id", "video_id"),
        Index("ix_generated_clips_highlight_id", "highlight_id"),
        Index(
            "uq_generated_clips_active_highlight",
            "highlight_id",
            unique=True,
            postgresql_where=text("status != 'failed'"),
        ),
        Index(
            "ix_generated_clips_queue",
            "created_at",
            "id",
            postgresql_where=text("status IN ('pending', 'processing')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    video_id: Mapped[UUID] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    highlight_id: Mapped[UUID] = mapped_column(Uuid)
    storage_key: Mapped[str | None] = mapped_column(String(1024), unique=True)
    status: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processing_lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    processing_lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_attempts: Mapped[int] = mapped_column(Integer, server_default="0")


class StorageDeletionModel(Base):
    __tablename__ = "storage_deletions"

    storage_key: Mapped[str] = mapped_column(String(1024), primary_key=True)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), index=True
    )
