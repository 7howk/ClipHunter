"""Import-by-link worker against a migrated disposable PostgreSQL database."""

import os
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from cliphunter.application.imports import DownloadedVideo, DownloadFailed, VideoImportWorker
from cliphunter.application.processing import StartVideoProcessing
from cliphunter.domain.entities import Video, VideoStatus
from cliphunter.infrastructure.database.models import StorageDeletionModel
from cliphunter.infrastructure.database.uow import SqlAlchemyUnitOfWork
from tests.integration.accounts import OWNER_ID, PROJECT, add_owner, remove_owner

pytestmark = [pytest.mark.anyio, pytest.mark.integration]
Database = tuple[AsyncEngine, Callable[[], SqlAlchemyUnitOfWork], Video]


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    def new_uow() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessions)

    video = Video.import_from(
        project_id=PROJECT.id, url="https://www.twitch.tv/videos/42", title=None
    )
    try:
        async with new_uow() as uow:
            await add_owner(uow)
            await uow.videos.add(video)
            await uow.commit()
        yield engine, new_uow, video
    finally:
        await remove_owner(engine)
        async with engine.begin() as connection:
            await connection.execute(
                delete(StorageDeletionModel).where(
                    StorageDeletionModel.storage_key.startswith(f"videos/{video.id}/")
                )
            )
        await engine.dispose()


class Downloader:
    def __init__(self, error: str | None = None) -> None:
        self.error = error
        self.urls: list[str] = []

    async def download(self, url: str, directory: Path) -> DownloadedVideo:
        self.urls.append(url)
        if self.error:
            raise DownloadFailed(self.error)
        path = directory / "source.mkv"
        path.write_bytes(b"video")
        return DownloadedVideo(path=path, title="Лучший стрим")


class Inspector:
    async def inspect(self, path: Path, extension: str) -> float:
        assert extension == ".mkv"
        return 7200.0


class Storage:
    """Only upload is used by the import worker."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    async def upload(
        self, path: Path, key: str, content_type: str, *, filename: str | None = None
    ) -> None:
        self.objects[key] = (path.read_bytes(), content_type)

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def sign_download(self, key: str, filename: str, *, expires_in: int) -> str:
        raise AssertionError

    def sign_internal(self, key: str, *, expires_in: int) -> str:
        raise AssertionError


async def test_import_stores_source_and_queues_analysis(database: Database) -> None:
    _, new_uow, video = database
    storage = Storage()
    downloader = Downloader()
    worker = VideoImportWorker(new_uow, downloader, Inspector(), storage, timeout=5)
    assert await worker.run_once()
    assert not await worker.run_once()
    assert downloader.urls == ["https://www.twitch.tv/videos/42"]
    async with new_uow() as uow:
        stored = await uow.videos.get(video.id, owner_id=OWNER_ID)
        claim = await uow.processing_queue.claim(timedelta(seconds=30))
    assert stored is not None and stored.status == VideoStatus.PROCESSING
    assert stored.title == "Лучший стрим" and stored.duration == 7200
    assert stored.storage_key in storage.objects
    assert storage.objects[stored.storage_key] == (b"video", "video/x-matroska")
    assert claim is not None and claim.video.id == video.id


async def test_failed_import_is_saved_and_can_be_retried(database: Database) -> None:
    _, new_uow, video = database
    worker = VideoImportWorker(
        new_uow, Downloader("Видео недоступно"), Inspector(), Storage(), timeout=5
    )
    assert await worker.run_once()
    async with new_uow() as uow:
        failed = await uow.videos.get(video.id)
    assert failed is not None and failed.status == VideoStatus.IMPORT_FAILED
    assert failed.error == "Видео недоступно" and failed.stage is None
    retried = await StartVideoProcessing(new_uow()).execute(OWNER_ID, video.id)
    assert retried.status == VideoStatus.IMPORTING
    ok = VideoImportWorker(new_uow, Downloader(), Inspector(), Storage(), timeout=5)
    assert await ok.run_once()


async def test_video_deleted_during_import_leaves_no_orphan(database: Database) -> None:
    engine, new_uow, video = database
    storage = Storage()

    class DeletingDownloader(Downloader):
        async def download(self, url: str, directory: Path) -> DownloadedVideo:
            async with new_uow() as uow:
                await uow.videos.delete(video.id)
                await uow.commit()
            return await super().download(url, directory)

    worker = VideoImportWorker(new_uow, DeletingDownloader(), Inspector(), storage, timeout=5)
    assert await worker.run_once()
    (key,) = storage.objects
    async with engine.connect() as connection:
        queued = await connection.scalar(
            select(StorageDeletionModel.storage_key).where(StorageDeletionModel.storage_key == key)
        )
    assert queued == key
