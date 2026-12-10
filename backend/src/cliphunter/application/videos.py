"""Video use cases; each one checks that the caller owns the video's project."""

import ipaddress
import logging
from urllib.parse import urlsplit
from uuid import UUID

from cliphunter.application.dto import (
    CreateVideoInput,
    ImportVideoInput,
    VideoOutput,
    VideoPage,
    VideoStatusOutput,
)
from cliphunter.application.interfaces import UnitOfWork
from cliphunter.application.projects import require_project
from cliphunter.application.storage_cleanup import clip_storage_keys
from cliphunter.domain.entities import Video
from cliphunter.domain.errors import InvalidInput, NotFound

logger = logging.getLogger(__name__)


async def require_video(
    uow: UnitOfWork, video_id: UUID, owner_id: UUID, *, for_update: bool = False
) -> Video:
    video = await uow.videos.get(video_id, owner_id=owner_id, for_update=for_update)
    if video is None:
        raise NotFound("Видео не найдено")
    return video


def validate_source_url(url: str) -> str:
    """Reject obviously local links early; the downloader re-checks resolved addresses."""
    parts = urlsplit(url)
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
        raise InvalidInput("Нужна ссылка вида https://… на страницу с видео")
    try:
        port = parts.port
    except ValueError:
        raise InvalidInput("Нужна ссылка вида https://… на страницу с видео") from None
    if port not in (None, 80, 443):
        raise InvalidInput("Ссылки с нестандартным портом не поддерживаются")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            raise InvalidInput("Ссылки на локальные адреса не поддерживаются") from None
        if "." not in host:
            raise InvalidInput("Нужна ссылка вида https://… на страницу с видео") from None
    else:
        if not address.is_global:
            raise InvalidInput("Ссылки на локальные адреса не поддерживаются")
    return url


class CreateVideo:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(
        self, owner_id: UUID, project_id: UUID, data: CreateVideoInput
    ) -> VideoOutput:
        video = Video(project_id=project_id, title=data.title)
        async with self.uow:
            await require_project(self.uow, project_id, owner_id)
            await self.uow.videos.add(video)
            await self.uow.commit()
        logger.info("Video created: %s", video.id)
        return VideoOutput.model_validate(video)


class ImportVideo:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(
        self, owner_id: UUID, project_id: UUID, data: ImportVideoInput
    ) -> VideoOutput:
        url = validate_source_url(data.url)
        video = Video.import_from(project_id=project_id, url=url, title=data.title)
        async with self.uow:
            await require_project(self.uow, project_id, owner_id)
            await self.uow.videos.add(video)
            await self.uow.commit()
        logger.info("Video import queued: %s", video.id)
        return VideoOutput.model_validate(video)


class GetVideo:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, video_id: UUID) -> VideoOutput:
        async with self.uow:
            video = await require_video(self.uow, video_id, owner_id)
        return VideoOutput.model_validate(video)


class GetVideoStatus:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, video_id: UUID) -> VideoStatusOutput:
        async with self.uow:
            video = await require_video(self.uow, video_id, owner_id)
        return VideoStatusOutput.model_validate(video)


class DeleteVideo:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, video_id: UUID) -> None:
        async with self.uow:
            video = await require_video(self.uow, video_id, owner_id, for_update=True)
            keys = clip_storage_keys(await self.uow.clips.list_for_video(video_id))
            if video.storage_key is not None:
                keys.append(video.storage_key)
            await self.uow.storage_cleanup.enqueue(keys)
            await self.uow.videos.delete(video_id)
            await self.uow.commit()


class ListVideos:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(
        self, owner_id: UUID, project_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> VideoPage:
        if not 1 <= limit <= 100 or offset < 0:
            raise InvalidInput("Некорректные параметры пагинации")
        async with self.uow:
            await require_project(self.uow, project_id, owner_id)
            videos, total = await self.uow.videos.list(
                project_id=project_id, limit=limit, offset=offset
            )
        return VideoPage(
            items=[VideoOutput.model_validate(v) for v in videos],
            total=total,
            limit=limit,
            offset=offset,
        )
