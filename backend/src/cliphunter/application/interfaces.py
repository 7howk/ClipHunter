"""Transaction boundary used by application use cases."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

from cliphunter.domain.repositories import (
    ClipQueue,
    ClipRepository,
    HighlightRepository,
    ProjectRepository,
    SessionRepository,
    StorageCleanupRepository,
    TranscriptRepository,
    UserRepository,
    VideoQueue,
    VideoRepository,
)


class UnitOfWork(Protocol):
    @property
    def users(self) -> UserRepository: ...

    @property
    def sessions(self) -> SessionRepository: ...

    @property
    def projects(self) -> ProjectRepository: ...

    @property
    def videos(self) -> VideoRepository: ...

    @property
    def transcripts(self) -> TranscriptRepository: ...

    @property
    def highlights(self) -> HighlightRepository: ...

    @property
    def clips(self) -> ClipRepository: ...

    @property
    def clip_queue(self) -> ClipQueue: ...

    @property
    def storage_cleanup(self) -> StorageCleanupRepository: ...

    @property
    def processing_queue(self) -> VideoQueue: ...

    @property
    def import_queue(self) -> VideoQueue: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    async def commit(self) -> None: ...


@dataclass(frozen=True)
class BufferedUpload:
    path: Path
    size: int


class UploadBuffer(Protocol):
    def receive(
        self,
        chunks: AsyncIterator[bytes],
        expected_size: int | None,
    ) -> AbstractAsyncContextManager[BufferedUpload]: ...


class VideoInspector(Protocol):
    async def inspect(self, path: Path, extension: str) -> float: ...


class ObjectStorage(Protocol):
    async def upload(
        self, path: Path, key: str, content_type: str, *, filename: str | None = None
    ) -> None: ...

    async def delete(self, key: str) -> None: ...

    def sign_download(self, key: str, filename: str, *, expires_in: int) -> str: ...

    def sign_view(self, key: str, content_type: str, *, expires_in: int) -> str:
        """A browser URL that plays the object inline in a <video> element."""
        ...

    def sign_internal(self, key: str, *, expires_in: int) -> str:
        """A short-lived URL that workers' media tools can read with range requests."""
        ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, password: str, encoded: str) -> bool: ...
