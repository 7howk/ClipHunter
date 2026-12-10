"""SQLAlchemy implementations of the domain repository ports."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import ScalarSelect, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from cliphunter.domain.entities import (
    ClipStatus,
    GeneratedClip,
    Highlight,
    ProcessingStage,
    Project,
    TranscriptSegment,
    User,
    Video,
    VideoStatus,
)
from cliphunter.domain.errors import Conflict, NotFound
from cliphunter.domain.repositories import ProjectSummary
from cliphunter.infrastructure.database.models import (
    GeneratedClipModel,
    HighlightModel,
    ProjectModel,
    TranscriptSegmentModel,
    UserModel,
    UserSessionModel,
    VideoModel,
)


def is_lock_unavailable(exc: DBAPIError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == "55P03"


def to_user(model: UserModel) -> User:
    return User(
        id=model.id,
        username=model.username,
        password_hash=model.password_hash,
        min_score=model.min_score,
        created_at=model.created_at,
    )


class SqlAlchemyUserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, user: User) -> None:
        self.session.add(UserModel(**vars(user)))
        try:
            await self.session.flush()
        except IntegrityError:
            raise Conflict("Это имя уже занято") from None

    async def get_by_username(self, username: str) -> User | None:
        model = await self.session.scalar(
            select(UserModel).where(func.lower(UserModel.username) == username.lower())
        )
        return None if model is None else to_user(model)

    async def get(self, user_id: UUID) -> User | None:
        model = await self.session.get(UserModel, user_id)
        return None if model is None else to_user(model)

    async def save(self, user: User) -> None:
        model = await self.session.get(UserModel, user.id)
        if model is None:
            raise RuntimeError("Cannot save a user that was not loaded")
        model.password_hash = user.password_hash
        model.min_score = user.min_score
        await self.session.flush()


class SqlAlchemySessionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, token_hash: str, user_id: UUID, expires_at: datetime) -> None:
        # Opportunistic cleanup keeps the table small without a scheduler.
        await self.session.execute(
            delete(UserSessionModel).where(UserSessionModel.expires_at <= func.now())
        )
        self.session.add(
            UserSessionModel(token_hash=token_hash, user_id=user_id, expires_at=expires_at)
        )
        await self.session.flush()

    async def get_user(self, token_hash: str) -> User | None:
        model = await self.session.scalar(
            select(UserModel)
            .join(UserSessionModel, UserSessionModel.user_id == UserModel.id)
            .where(
                UserSessionModel.token_hash == token_hash,
                UserSessionModel.expires_at > func.now(),
            )
        )
        return None if model is None else to_user(model)

    async def delete(self, token_hash: str) -> None:
        await self.session.execute(
            delete(UserSessionModel).where(UserSessionModel.token_hash == token_hash)
        )

    async def delete_others(self, user_id: UUID, keep_token_hash: str) -> None:
        await self.session.execute(
            delete(UserSessionModel).where(
                UserSessionModel.user_id == user_id,
                UserSessionModel.token_hash != keep_token_hash,
            )
        )


def to_project(model: ProjectModel) -> Project:
    return Project(
        id=model.id,
        owner_id=model.owner_id,
        title=model.title,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def video_count() -> ScalarSelect[int]:
    return (
        select(func.count())
        .select_from(VideoModel)
        .where(VideoModel.project_id == ProjectModel.id)
        .scalar_subquery()
    )


class SqlAlchemyProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, project: Project) -> None:
        self.session.add(ProjectModel(**vars(project)))
        await self.session.flush()

    async def get(
        self, project_id: UUID, *, owner_id: UUID, for_update: bool = False
    ) -> ProjectSummary | None:
        stmt = select(ProjectModel).where(
            ProjectModel.id == project_id, ProjectModel.owner_id == owner_id
        )
        if for_update:
            stmt = stmt.with_for_update(nowait=True)
        try:
            model = await self.session.scalar(stmt)
        except DBAPIError as exc:
            if is_lock_unavailable(exc):
                raise Conflict("С проектом уже выполняется другая операция") from None
            raise
        if model is None:
            return None
        count = await self.session.scalar(
            select(func.count()).select_from(VideoModel).where(VideoModel.project_id == model.id)
        )
        return ProjectSummary(to_project(model), int(count or 0))

    async def list(
        self, *, owner_id: UUID, limit: int, offset: int
    ) -> tuple[list[ProjectSummary], int]:
        total = await self.session.scalar(
            select(func.count()).select_from(ProjectModel).where(ProjectModel.owner_id == owner_id)
        )
        stmt = (
            select(ProjectModel, video_count())
            .where(ProjectModel.owner_id == owner_id)
            .order_by(ProjectModel.created_at.desc(), ProjectModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).all()
        return [ProjectSummary(to_project(model), int(count)) for model, count in rows], int(
            total or 0
        )

    async def save(self, project: Project) -> None:
        model = await self.session.get(ProjectModel, project.id)
        if model is None:
            raise RuntimeError("Cannot save a project that was not loaded")
        model.title = project.title
        model.updated_at = project.updated_at
        await self.session.flush()

    async def delete(self, project_id: UUID) -> None:
        await self.session.execute(delete(ProjectModel).where(ProjectModel.id == project_id))


def to_entity(model: VideoModel) -> Video:
    return Video(
        id=model.id,
        project_id=model.project_id,
        title=model.title,
        source_url=model.source_url,
        original_filename=model.original_filename,
        storage_key=model.storage_key,
        file_size=model.file_size,
        duration=model.duration,
        status=VideoStatus(model.status),
        stage=ProcessingStage(model.stage) if model.stage is not None else None,
        error=model.error,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlAlchemyVideoRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, video: Video) -> None:
        self.session.add(VideoModel(**vars(video)))
        await self.session.flush()

    async def get(
        self, video_id: UUID, *, owner_id: UUID | None = None, for_update: bool = False
    ) -> Video | None:
        stmt = select(VideoModel).where(VideoModel.id == video_id)
        if owner_id is not None:
            stmt = stmt.join(ProjectModel, ProjectModel.id == VideoModel.project_id).where(
                ProjectModel.owner_id == owner_id
            )
        if for_update:
            stmt = stmt.with_for_update(of=VideoModel, nowait=True)
        try:
            model = await self.session.scalar(stmt)
        except DBAPIError as exc:
            if is_lock_unavailable(exc):
                raise Conflict("С видео уже выполняется другая операция") from None
            raise
        return None if model is None else to_entity(model)

    async def list_storage_keys(self, project_id: UUID) -> list[str]:
        # Lock every video first: an upload or import holding one must finish (409 now)
        # rather than attach a file after its keys were read and leave it orphaned.
        try:
            locked = await self.session.scalars(
                select(VideoModel)
                .where(VideoModel.project_id == project_id)
                .with_for_update(nowait=True)
            )
        except DBAPIError as exc:
            if is_lock_unavailable(exc):
                raise Conflict("В проект сейчас загружается видео. Попробуйте позже.") from None
            raise
        originals = [video.storage_key for video in locked]
        clips = await self.session.scalars(
            select(GeneratedClipModel)
            .join(VideoModel, VideoModel.id == GeneratedClipModel.video_id)
            .where(VideoModel.project_id == project_id)
        )
        keys = {key for key in originals if key}
        for clip in map(to_clip, clips):
            # An unfinished render may still upload to its output key.
            keys.add(clip.output_key)
            if clip.storage_key:
                keys.add(clip.storage_key)
        return sorted(keys)

    async def list(self, *, project_id: UUID, limit: int, offset: int) -> tuple[list[Video], int]:
        total = await self.session.scalar(
            select(func.count()).select_from(VideoModel).where(VideoModel.project_id == project_id)
        )
        stmt = (
            select(VideoModel)
            .where(VideoModel.project_id == project_id)
            .order_by(VideoModel.created_at.desc(), VideoModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        models = await self.session.scalars(stmt)
        return [to_entity(model) for model in models], int(total or 0)

    async def save(self, video: Video) -> None:
        model = await self.session.get(VideoModel, video.id)
        if model is None:
            raise RuntimeError("Cannot save a video that was not loaded")
        for name, value in vars(video).items():
            setattr(model, name, value)
        await self.session.flush()

    async def delete(self, video_id: UUID) -> None:
        await self.session.execute(delete(VideoModel).where(VideoModel.id == video_id))


class SqlAlchemyTranscriptRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_many(self, segments: Sequence[TranscriptSegment]) -> None:
        self.session.add_all(TranscriptSegmentModel(**vars(segment)) for segment in segments)
        await self.session.flush()

    async def list_for_video(self, video_id: UUID) -> list[TranscriptSegment]:
        stmt = (
            select(TranscriptSegmentModel)
            .where(TranscriptSegmentModel.video_id == video_id)
            .order_by(TranscriptSegmentModel.start_time, TranscriptSegmentModel.end_time)
        )
        return [
            TranscriptSegment(
                id=model.id,
                video_id=model.video_id,
                start_time=model.start_time,
                end_time=model.end_time,
                text=model.text,
            )
            for model in await self.session.scalars(stmt)
        ]

    async def delete_for_video(self, video_id: UUID) -> None:
        await self.session.execute(
            delete(TranscriptSegmentModel).where(TranscriptSegmentModel.video_id == video_id)
        )


def to_highlight(model: HighlightModel) -> Highlight:
    return Highlight(
        id=model.id,
        video_id=model.video_id,
        start_time=model.start_time,
        end_time=model.end_time,
        score=model.score,
        category=model.category,
        title=model.title,
        description=model.description,
        reason=model.reason,
    )


class SqlAlchemyHighlightRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_many(self, highlights: Sequence[Highlight]) -> None:
        self.session.add_all(HighlightModel(**vars(highlight)) for highlight in highlights)
        await self.session.flush()

    async def get(self, highlight_id: UUID) -> Highlight | None:
        model = await self.session.get(HighlightModel, highlight_id)
        return None if model is None else to_highlight(model)

    async def list_for_video(self, video_id: UUID, *, min_score: int) -> list[Highlight]:
        stmt = (
            select(HighlightModel)
            .where(HighlightModel.video_id == video_id, HighlightModel.score >= min_score)
            .order_by(HighlightModel.score.desc(), HighlightModel.start_time, HighlightModel.id)
        )
        return [to_highlight(model) for model in await self.session.scalars(stmt)]

    async def delete_for_video(self, video_id: UUID) -> None:
        await self.session.execute(
            delete(HighlightModel).where(HighlightModel.video_id == video_id)
        )


class SqlAlchemyClipRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, clip: GeneratedClip) -> None:
        self.session.add(GeneratedClipModel(**vars(clip)))
        await self.session.flush()

    async def get(self, clip_id: UUID) -> GeneratedClip | None:
        model = await self.session.get(GeneratedClipModel, clip_id)
        return None if model is None else to_clip(model)

    async def add_or_get_active(self, clip: GeneratedClip) -> GeneratedClip:
        existing = await self.session.scalar(
            select(GeneratedClipModel).where(
                GeneratedClipModel.highlight_id == clip.highlight_id,
                GeneratedClipModel.status != ClipStatus.FAILED,
            )
        )
        if existing is not None:
            return to_clip(existing)
        # Deletion locks the video before cascading to the highlight. Take the
        # parent lock first so the two INSERT foreign keys cannot reverse that order.
        if not await lock_clip_video(self.session, clip.video_id):
            raise NotFound("Хайлайт не найден")
        stmt = (
            insert(GeneratedClipModel)
            .values(**vars(clip))
            .on_conflict_do_update(
                index_elements=[GeneratedClipModel.highlight_id],
                index_where=text("status != 'failed'"),
                set_={"id": GeneratedClipModel.id},
            )
            .returning(GeneratedClipModel)
        )
        try:
            model = (await self.session.scalars(stmt)).one()
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23503":
                raise NotFound("Хайлайт не найден") from None
            raise
        return to_clip(model)

    async def list_for_video(self, video_id: UUID) -> list[GeneratedClip]:
        stmt = select(GeneratedClipModel).where(GeneratedClipModel.video_id == video_id)
        return [to_clip(model) for model in await self.session.scalars(stmt)]

    async def save(self, clip: GeneratedClip) -> None:
        model = await self.session.get(GeneratedClipModel, clip.id)
        if model is None:
            raise RuntimeError("Cannot save a clip that was not loaded")
        model.status = clip.status
        model.storage_key = clip.storage_key
        model.processing_lease_token = None
        model.processing_lease_until = None
        model.processing_attempts = 0
        await self.session.flush()


def to_clip(model: GeneratedClipModel) -> GeneratedClip:
    return GeneratedClip(
        id=model.id,
        video_id=model.video_id,
        highlight_id=model.highlight_id,
        storage_key=model.storage_key,
        status=ClipStatus(model.status),
        created_at=model.created_at,
    )


async def lock_clip_video(session: AsyncSession, video_id: UUID) -> bool:
    stmt = (
        select(VideoModel.id)
        .where(VideoModel.id == video_id)
        .with_for_update(read=True, key_share=True)
    )
    return await session.scalar(stmt) is not None
