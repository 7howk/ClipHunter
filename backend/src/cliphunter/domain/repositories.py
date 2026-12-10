"""Repository ports implemented by the infrastructure layer."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from cliphunter.domain.entities import (
    GeneratedClip,
    Highlight,
    Project,
    TranscriptSegment,
    User,
    Video,
)


class UserRepository(Protocol):
    async def add(self, user: User) -> None: ...

    async def get_by_username(self, username: str) -> User | None: ...

    async def get(self, user_id: UUID) -> User | None: ...

    async def save(self, user: User) -> None: ...


class SessionRepository(Protocol):
    async def add(self, token_hash: str, user_id: UUID, expires_at: datetime) -> None: ...

    async def get_user(self, token_hash: str) -> User | None: ...

    async def delete(self, token_hash: str) -> None: ...

    async def delete_others(self, user_id: UUID, keep_token_hash: str) -> None: ...


@dataclass(frozen=True)
class ProjectSummary:
    project: Project
    video_count: int


class ProjectRepository(Protocol):
    async def add(self, project: Project) -> None: ...

    async def get(
        self, project_id: UUID, *, owner_id: UUID, for_update: bool = False
    ) -> ProjectSummary | None: ...

    async def list(
        self, *, owner_id: UUID, limit: int, offset: int
    ) -> tuple[list[ProjectSummary], int]: ...

    async def save(self, project: Project) -> None: ...

    async def delete(self, project_id: UUID) -> None: ...


class VideoRepository(Protocol):
    async def add(self, video: Video) -> None: ...

    async def list_storage_keys(self, project_id: UUID) -> list[str]:
        """Lock the project's videos and return their originals and clips for deletion."""
        ...

    async def get(
        self, video_id: UUID, *, owner_id: UUID | None = None, for_update: bool = False
    ) -> Video | None:
        """Return the video; with owner_id, only when that user owns its project."""
        ...

    async def list(
        self, *, project_id: UUID, limit: int, offset: int
    ) -> tuple[list[Video], int]: ...

    async def save(self, video: Video) -> None: ...

    async def delete(self, video_id: UUID) -> None: ...


class TranscriptRepository(Protocol):
    async def add_many(self, segments: Sequence[TranscriptSegment]) -> None: ...

    async def list_for_video(self, video_id: UUID) -> list[TranscriptSegment]: ...

    async def delete_for_video(self, video_id: UUID) -> None: ...


class HighlightRepository(Protocol):
    async def add_many(self, highlights: Sequence[Highlight]) -> None: ...

    async def get(self, highlight_id: UUID) -> Highlight | None: ...

    async def list_for_video(self, video_id: UUID, *, min_score: int) -> list[Highlight]: ...

    async def delete_for_video(self, video_id: UUID) -> None: ...


class ClipRepository(Protocol):
    async def add(self, clip: GeneratedClip) -> None: ...

    async def get(self, clip_id: UUID) -> GeneratedClip | None: ...

    async def add_or_get_active(self, clip: GeneratedClip) -> GeneratedClip: ...

    async def list_for_video(self, video_id: UUID) -> list[GeneratedClip]: ...

    async def save(self, clip: GeneratedClip) -> None: ...


@dataclass(frozen=True)
class ClipClaim:
    clip: GeneratedClip
    token: UUID
    attempt: int


class ClipQueue(Protocol):
    async def claim(self, lease: timedelta) -> ClipClaim | None: ...

    async def renew(self, claim: ClipClaim, lease: timedelta) -> bool: ...

    async def lock_claimed_clip(self, claim: ClipClaim) -> GeneratedClip | None: ...


class StorageCleanupRepository(Protocol):
    async def enqueue(self, keys: Sequence[str]) -> None: ...

    async def claim(self) -> str | None: ...

    async def complete(self, key: str) -> None: ...

    async def postpone(self, key: str) -> None: ...


@dataclass(frozen=True)
class VideoClaim:
    video: Video
    token: UUID
    attempt: int


class VideoQueue(Protocol):
    """Lease-based queue over videos in one status (importing or processing)."""

    async def claim(self, lease: timedelta) -> VideoClaim | None: ...

    async def renew(self, claim: VideoClaim, lease: timedelta) -> bool: ...

    async def lock_claimed_video(self, claim: VideoClaim) -> Video | None: ...

    async def reset(self, video_id: UUID) -> None: ...
