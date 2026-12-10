"""Download videos from links in the worker, store them and hand them to analysis."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol
from uuid import uuid4

from cliphunter.application.interfaces import ObjectStorage, UnitOfWork, VideoInspector
from cliphunter.application.leases import LEASE, MAX_ATTEMPTS, LeaseLost, run_with_lease
from cliphunter.application.upload import VIDEO_TYPES
from cliphunter.domain.errors import AppError
from cliphunter.domain.repositories import VideoClaim

logger = logging.getLogger(__name__)


class DownloadFailed(Exception):
    """A user-facing download failure with a safe Russian message."""


@dataclass(frozen=True)
class DownloadedVideo:
    path: Path
    title: str | None

    @property
    def extension(self) -> str:
        return self.path.suffix.lower()


class VideoDownloader(Protocol):
    async def download(self, url: str, directory: Path) -> DownloadedVideo: ...


@dataclass(frozen=True)
class StoredSource:
    key: str
    filename: str
    size: int
    duration: float
    title: str | None


class VideoImportWorker:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        downloader: VideoDownloader,
        inspector: VideoInspector,
        storage: ObjectStorage | None,
        *,
        timeout: float,
    ) -> None:
        self.uow_factory = uow_factory
        self.downloader = downloader
        self.inspector = inspector
        self.storage = storage
        self.timeout = timeout

    async def run_once(self) -> bool:
        async with self.uow_factory() as uow:
            claim = await uow.import_queue.claim(LEASE)
            if claim is None:
                return False
            await uow.commit()
        if claim.attempt > MAX_ATTEMPTS:
            await self._fail(claim, "Скачивание прерывалось несколько раз. Попробуйте снова.")
        elif self.storage is None:
            await self._fail(claim, "Хранилище не настроено. Обратитесь к администратору.")
        else:
            await self._import(claim, self.storage)
        return True

    async def _import(self, claim: VideoClaim, storage: ObjectStorage) -> None:
        try:
            async with asyncio.timeout(self.timeout):
                source = await run_with_lease(
                    self._fetch(claim, storage), partial(self._renew, claim)
                )
        except TimeoutError:
            await self._fail(claim, "Скачивание заняло слишком много времени.")
        except LeaseLost:
            return
        except (DownloadFailed, AppError) as exc:
            await self._fail(claim, str(exc))
        except Exception as exc:
            logger.warning("Video import failed for %s: %s", claim.video.id, type(exc).__name__)
            await self._fail(claim, "Не удалось скачать видео по ссылке. Попробуйте снова.")
        else:
            await self._publish(claim, storage, source)

    async def _fetch(self, claim: VideoClaim, storage: ObjectStorage) -> StoredSource:
        url = claim.video.source_url
        if url is None:
            raise DownloadFailed("У видео нет ссылки для скачивания.")
        with TemporaryDirectory(prefix="cliphunter-import-") as name:
            downloaded = await self.downloader.download(url, Path(name))
            if downloaded.extension not in VIDEO_TYPES:
                raise DownloadFailed("Сайт отдал видео в неподдерживаемом формате.")
            duration = await self.inspector.inspect(downloaded.path, downloaded.extension)
            key = f"videos/{claim.video.id}/original/{uuid4()}{downloaded.extension}"
            content_type = sorted(VIDEO_TYPES[downloaded.extension])[0]
            await storage.upload(downloaded.path, key, content_type)
            return StoredSource(
                key=key,
                filename=f"source{downloaded.extension}",
                size=downloaded.path.stat().st_size,
                duration=duration,
                title=downloaded.title,
            )

    async def _renew(self, claim: VideoClaim) -> bool:
        async with self.uow_factory() as uow:
            renewed = await uow.import_queue.renew(claim, LEASE)
            await uow.commit()
        return renewed

    async def _publish(
        self, claim: VideoClaim, storage: ObjectStorage, source: StoredSource
    ) -> None:
        async with self.uow_factory() as uow:
            video = await uow.import_queue.lock_claimed_video(claim)
            if video is None:
                # The video was deleted meanwhile; nothing references the new object.
                await uow.storage_cleanup.enqueue([source.key])
                await uow.commit()
                return
            video.complete_import(
                filename=source.filename,
                storage_key=source.key,
                size=source.size,
                duration=source.duration,
                title=source.title,
            )
            await uow.videos.save(video)
            await uow.import_queue.reset(video.id)
            await uow.commit()
        logger.info("Video imported and queued for analysis: %s", claim.video.id)

    async def _fail(self, claim: VideoClaim, message: str) -> None:
        async with self.uow_factory() as uow:
            video = await uow.import_queue.lock_claimed_video(claim)
            if video is None:
                return
            video.fail_import(message)
            await uow.videos.save(video)
            await uow.import_queue.reset(video.id)
            await uow.commit()
