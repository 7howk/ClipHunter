"""In-memory transaction/repository doubles for isolated use-case and HTTP tests."""

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import TracebackType
from typing import Self
from uuid import UUID, uuid4

from cliphunter.domain.entities import Project, User, Video
from cliphunter.domain.errors import Conflict
from cliphunter.domain.repositories import ProjectSummary

OWNER = uuid4()
PROJECT = Project(owner_id=OWNER, title="Тестовый проект")


def make_video(title: str = "Test", **fields: object) -> Video:
    return Video(project_id=PROJECT.id, title=title, **fields)  # type: ignore[arg-type]


@dataclass
class MemoryDb:
    users: dict[UUID, User] = field(default_factory=dict)
    sessions: dict[str, tuple[UUID, datetime]] = field(default_factory=dict)
    projects: dict[UUID, Project] = field(default_factory=lambda: {PROJECT.id: deepcopy(PROJECT)})


class MemoryVideoRepository:
    def __init__(self, videos: dict[UUID, Video], db: MemoryDb) -> None:
        self.data = videos
        self.db = db

    async def add(self, video: Video) -> None:
        self.data[video.id] = deepcopy(video)

    async def get(
        self, video_id: UUID, *, owner_id: UUID | None = None, for_update: bool = False
    ) -> Video | None:
        video = self.data.get(video_id)
        if video is None:
            return None
        project = self.db.projects.get(video.project_id)
        if owner_id is not None and (project is None or project.owner_id != owner_id):
            return None
        return deepcopy(video)

    async def list_storage_keys(self, project_id: UUID) -> list[str]:
        return sorted(
            v.storage_key
            for v in self.data.values()
            if v.project_id == project_id and v.storage_key
        )

    async def list(self, *, project_id: UUID, limit: int, offset: int) -> tuple[list[Video], int]:
        items = sorted(
            (v for v in self.data.values() if v.project_id == project_id),
            key=lambda v: (v.created_at, v.id),
            reverse=True,
        )
        return deepcopy(items[offset : offset + limit]), len(items)

    async def save(self, video: Video) -> None:
        self.data[video.id] = deepcopy(video)

    async def delete(self, video_id: UUID) -> None:
        self.data.pop(video_id, None)


class MemoryUserRepository:
    def __init__(self, db: MemoryDb) -> None:
        self.db = db

    async def add(self, user: User) -> None:
        if await self.get_by_username(user.username) is not None:
            raise Conflict("Это имя уже занято")
        self.db.users[user.id] = deepcopy(user)

    async def get_by_username(self, username: str) -> User | None:
        for user in self.db.users.values():
            if user.username.lower() == username.lower():
                return deepcopy(user)
        return None

    async def get(self, user_id: UUID) -> User | None:
        return deepcopy(self.db.users.get(user_id))

    async def save(self, user: User) -> None:
        self.db.users[user.id] = deepcopy(user)


class MemorySessionRepository:
    def __init__(self, db: MemoryDb) -> None:
        self.db = db

    async def add(self, token_hash: str, user_id: UUID, expires_at: datetime) -> None:
        self.db.sessions[token_hash] = (user_id, expires_at)

    async def get_user(self, token_hash: str) -> User | None:
        entry = self.db.sessions.get(token_hash)
        if entry is None or entry[1] <= datetime.now(UTC):
            return None
        return deepcopy(self.db.users.get(entry[0]))

    async def delete(self, token_hash: str) -> None:
        self.db.sessions.pop(token_hash, None)

    async def delete_others(self, user_id: UUID, keep_token_hash: str) -> None:
        for token_hash, (owner, _) in list(self.db.sessions.items()):
            if owner == user_id and token_hash != keep_token_hash:
                del self.db.sessions[token_hash]


class MemoryProjectRepository:
    def __init__(self, db: MemoryDb, videos: dict[UUID, Video]) -> None:
        self.db = db
        self.videos = videos

    def _summary(self, project: Project) -> ProjectSummary:
        count = sum(1 for v in self.videos.values() if v.project_id == project.id)
        return ProjectSummary(deepcopy(project), count)

    async def add(self, project: Project) -> None:
        self.db.projects[project.id] = deepcopy(project)

    async def get(
        self, project_id: UUID, *, owner_id: UUID, for_update: bool = False
    ) -> ProjectSummary | None:
        project = self.db.projects.get(project_id)
        if project is None or project.owner_id != owner_id:
            return None
        return self._summary(project)

    async def list(
        self, *, owner_id: UUID, limit: int, offset: int
    ) -> tuple[list[ProjectSummary], int]:
        items = sorted(
            (p for p in self.db.projects.values() if p.owner_id == owner_id),
            key=lambda p: (p.created_at, p.id),
            reverse=True,
        )
        return [self._summary(p) for p in items[offset : offset + limit]], len(items)

    async def save(self, project: Project) -> None:
        self.db.projects[project.id] = deepcopy(project)

    async def delete(self, project_id: UUID) -> None:
        self.db.projects.pop(project_id, None)
        for video_id in [v.id for v in self.videos.values() if v.project_id == project_id]:
            self.videos.pop(video_id)


class MemoryStorageCleanup:
    def __init__(self) -> None:
        self.keys: list[str] = []

    async def enqueue(self, keys: list[str]) -> None:
        self.keys.extend(keys)


class MemoryClips:
    async def list_for_video(self, video_id: UUID) -> list[object]:
        return []

    async def get(self, clip_id: UUID) -> None:
        return None


class MemoryHighlights:
    async def get(self, highlight_id: UUID) -> None:
        return None


class MemoryQueue:
    async def reset(self, video_id: UUID) -> None:
        return None


class MemoryUnitOfWork:
    """Copies state on enter and publishes it on commit, like a transaction."""

    def __init__(self, store: dict[UUID, Video], db: MemoryDb | None = None) -> None:
        self.store = store
        self.db = db if db is not None else MemoryDb()
        self.storage_cleanup = MemoryStorageCleanup()
        self.clips = MemoryClips()
        self.highlights = MemoryHighlights()
        self.import_queue = MemoryQueue()

    async def __aenter__(self) -> Self:
        self.working = deepcopy(self.db)
        self.videos = MemoryVideoRepository(deepcopy(self.store), self.working)
        self.users = MemoryUserRepository(self.working)
        self.sessions = MemorySessionRepository(self.working)
        self.projects = MemoryProjectRepository(self.working, self.videos.data)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    async def commit(self) -> None:
        self.store.clear()
        self.store.update(deepcopy(self.videos.data))
        self.db.users = deepcopy(self.working.users)
        self.db.sessions = deepcopy(self.working.sessions)
        self.db.projects = deepcopy(self.working.projects)


TEST_TOKEN = "test-session-token"


def signed_in_db() -> MemoryDb:
    """A database where OWNER (who owns PROJECT) has an open session for TEST_TOKEN."""
    from cliphunter.application.auth import hash_token

    db = MemoryDb()
    db.users[OWNER] = User(id=OWNER, username="owner", password_hash="unused")
    db.sessions[hash_token(TEST_TOKEN)] = (OWNER, datetime.max.replace(tzinfo=UTC))
    return db
