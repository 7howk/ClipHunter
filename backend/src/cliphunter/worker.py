"""Composition root for the separate PostgreSQL processing worker."""

import asyncio
import logging
import signal
from collections.abc import Awaitable, Callable

from httpx2 import AsyncBaseTransport, AsyncClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cliphunter.application.clip_worker import ClipGenerationWorker
from cliphunter.application.imports import VideoImportWorker
from cliphunter.application.pipeline import AnalyzeVideo
from cliphunter.application.processing import (
    AnalysisFailed,
    ProcessingHooks,
    ProcessingResult,
    VideoProcessingWorker,
)
from cliphunter.application.storage_cleanup import StorageCleanupWorker
from cliphunter.domain.entities import Video
from cliphunter.infrastructure.config import Settings
from cliphunter.infrastructure.database.uow import SqlAlchemyUnitOfWork
from cliphunter.infrastructure.downloader import YtDlpDownloader
from cliphunter.infrastructure.groq import GroqAnalysis
from cliphunter.infrastructure.media import FFmpegAudio, FFmpegClipRenderer
from cliphunter.infrastructure.storage import create_storage
from cliphunter.infrastructure.uploads import FFprobeVideoInspector

logger = logging.getLogger(__name__)


async def unavailable_analysis(_: Video, __: ProcessingHooks) -> ProcessingResult:
    raise AnalysisFailed("Сервис обработки не настроен. Обратитесь к администратору.")


async def poll(run_once: Callable[[], Awaitable[bool]]) -> None:
    while True:
        try:
            if await run_once():
                continue
        except (OSError, SQLAlchemyError) as exc:
            logger.warning("Worker operation failed: %s", type(exc).__name__)
        await asyncio.sleep(1)


async def run(settings: Settings, *, groq_transport: AsyncBaseTransport | None = None) -> None:
    if settings.database_url is None:
        raise SystemExit("Для worker требуется DATABASE_URL")
    engine = create_async_engine(settings.database_url.get_secret_value(), pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessions)

    storage = create_storage(settings)
    key = settings.groq_api_key.get_secret_value().strip() if settings.groq_api_key else ""
    llm_key = settings.llm_api_key.get_secret_value().strip() if settings.llm_api_key else ""
    # Never send the Groq key to another provider.
    ranking_key = llm_key if settings.llm_base_url else key
    try:
        async with (
            AsyncClient(
                base_url="https://api.groq.com/openai/v1/",
                headers={"Authorization": f"Bearer {key}"} if key else {},
                timeout=settings.groq_timeout_seconds,
                transport=groq_transport,
            ) as client,
            AsyncClient(
                base_url=settings.llm_base_url or "https://api.groq.com/openai/v1/",
                headers={"Authorization": f"Bearer {ranking_key}"} if ranking_key else {},
                timeout=settings.groq_timeout_seconds,
                transport=groq_transport,
            ) as llm_client,
        ):
            groq = GroqAnalysis(
                client,
                stt_model=settings.groq_stt_model,
                llm_model=settings.groq_llm_model,
                stt_fallbacks=Settings.model_list(settings.groq_stt_fallback_models),
                llm_fallbacks=Settings.model_list(settings.groq_llm_fallback_models),
                ranking_concurrency=settings.ranking_concurrency,
                spread_models=settings.ranking_spread_models,
                llm_client=llm_client,
                reasoning_effort=settings.llm_reasoning_effort or None,
            )
            analyze = (
                AnalyzeVideo(
                    storage,
                    FFmpegAudio(),
                    groq,
                    groq,
                    concurrency=settings.transcription_concurrency,
                ).execute
                if key and storage is not None
                else unavailable_analysis
            )
            video_worker = VideoProcessingWorker(
                uow_factory,
                analyze,
                timeout=settings.processing_timeout_seconds,
            )
            clip_worker = ClipGenerationWorker(
                uow_factory,
                storage,
                FFmpegClipRenderer(timeout=settings.clip_timeout_seconds),
                timeout=settings.clip_timeout_seconds,
            )
            import_worker = VideoImportWorker(
                uow_factory,
                YtDlpDownloader(
                    format=settings.ytdlp_format,
                    max_bytes=settings.max_upload_size_mb * 1024 * 1024,
                    max_duration=settings.max_video_duration_seconds,
                    concurrent_fragments=settings.ytdlp_concurrent_fragments,
                    cookies_file=settings.ytdlp_cookies_file,
                ),
                FFprobeVideoInspector(
                    settings.max_video_duration_seconds,
                    timeout=settings.ffprobe_timeout_seconds,
                ),
                storage,
                timeout=settings.import_timeout_seconds,
            )
            # Each loop claims its own row (SKIP LOCKED), so several videos move at once.
            async with asyncio.TaskGroup() as tasks:
                for _ in range(settings.worker_processing_concurrency):
                    tasks.create_task(poll(video_worker.run_once))
                for _ in range(settings.worker_import_concurrency):
                    tasks.create_task(poll(import_worker.run_once))
                for _ in range(settings.worker_clip_concurrency):
                    tasks.create_task(poll(clip_worker.run_once))
                if storage is not None:
                    cleanup_worker = StorageCleanupWorker(uow_factory, storage)
                    tasks.create_task(poll(cleanup_worker.run_once))
    finally:
        await engine.dispose()
        if storage is not None:
            storage.close()


async def main() -> None:
    task = asyncio.create_task(run(Settings()))
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
