"""One SQLAlchemy session per application transaction."""

from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from cliphunter.domain.entities import VideoStatus
from cliphunter.infrastructure.database.clip_queue import SqlAlchemyClipQueue
from cliphunter.infrastructure.database.repositories import (
    SqlAlchemyClipRepository,
    SqlAlchemyHighlightRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemySessionRepository,
    SqlAlchemyTranscriptRepository,
    SqlAlchemyUserRepository,
    SqlAlchemyVideoRepository,
)
from cliphunter.infrastructure.database.storage_cleanup import SqlAlchemyStorageCleanup
from cliphunter.infrastructure.database.video_queue import SqlAlchemyVideoQueue


class SqlAlchemyUnitOfWork:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = sessions

    async def __aenter__(self) -> Self:
        self.session = self.session_factory()
        self.users = SqlAlchemyUserRepository(self.session)
        self.sessions = SqlAlchemySessionRepository(self.session)
        self.projects = SqlAlchemyProjectRepository(self.session)
        self.videos = SqlAlchemyVideoRepository(self.session)
        self.transcripts = SqlAlchemyTranscriptRepository(self.session)
        self.highlights = SqlAlchemyHighlightRepository(self.session)
        self.clips = SqlAlchemyClipRepository(self.session)
        self.clip_queue = SqlAlchemyClipQueue(self.session)
        self.processing_queue = SqlAlchemyVideoQueue(self.session, VideoStatus.PROCESSING)
        self.import_queue = SqlAlchemyVideoQueue(self.session, VideoStatus.IMPORTING)
        self.storage_cleanup = SqlAlchemyStorageCleanup(self.session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.session.close()

    async def commit(self) -> None:
        await self.session.commit()
