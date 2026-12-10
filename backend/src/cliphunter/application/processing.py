"""Schedule video processing and publish results from a dedicated worker."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Any
from uuid import UUID

from cliphunter.application.dto import VideoOutput
from cliphunter.application.interfaces import UnitOfWork
from cliphunter.application.leases import LEASE, MAX_ATTEMPTS, LeaseLost, run_with_lease
from cliphunter.application.storage_cleanup import clip_storage_keys
from cliphunter.application.videos import require_video
from cliphunter.domain.entities import (
    Highlight,
    ProcessingStage,
    TranscriptSegment,
    Video,
    VideoStatus,
)
from cliphunter.domain.repositories import VideoClaim

logger = logging.getLogger(__name__)
StageReporter = Callable[[ProcessingStage], Awaitable[None]]


@dataclass(frozen=True)
class ProcessingHooks:
    """Callbacks bound to the worker's claim: progress and a durable transcript checkpoint."""

    report_stage: StageReporter
    load_transcript: Callable[[], Awaitable[list[TranscriptSegment]]]
    save_transcript: Callable[[Sequence[TranscriptSegment]], Awaitable[None]]


class AnalysisFailed(Exception):
    """A user-facing processing failure with a safe Russian message."""


class StartVideoProcessing:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, video_id: UUID) -> VideoOutput:
        """Queue analysis, or retry the download when an import failed."""
        async with self.uow:
            video = await require_video(self.uow, video_id, owner_id, for_update=True)
            if video.status == VideoStatus.IMPORT_FAILED:
                video.retry_import()
                await self.uow.import_queue.reset(video.id)
                await self.uow.videos.save(video)
                await self.uow.commit()
                return VideoOutput.model_validate(video)
            video.start_processing()
            clips = await self.uow.clips.list_for_video(video.id)
            await self.uow.storage_cleanup.enqueue(clip_storage_keys(clips))
            await self.uow.highlights.delete_for_video(video.id)
            # The transcript stays: a retry reuses it instead of spending speech quota again.
            await self.uow.processing_queue.reset(video.id)
            await self.uow.videos.save(video)
            await self.uow.commit()
        return VideoOutput.model_validate(video)


@dataclass(frozen=True)
class ProcessingResult:
    segments: list[TranscriptSegment] = field(default_factory=list)
    highlights: list[Highlight] = field(default_factory=list)


class VideoProcessingWorker:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        analyze: Callable[[Video, ProcessingHooks], Coroutine[Any, Any, ProcessingResult]],
        *,
        timeout: float,
    ) -> None:
        self.uow_factory = uow_factory
        self.analyze = analyze
        self.timeout = timeout

    async def run_once(self) -> bool:
        async with self.uow_factory() as uow:
            claim = await uow.processing_queue.claim(LEASE)
            if claim is None:
                return False
            video = claim.video
            if claim.attempt > MAX_ATTEMPTS:
                video.fail_processing("Обработка прерывалась несколько раз. Запустите её снова.")
                await uow.processing_queue.reset(video.id)
            else:
                video.set_processing_stage(ProcessingStage.EXTRACTING_AUDIO)
            await uow.videos.save(video)
            await uow.commit()
        if claim.attempt <= MAX_ATTEMPTS:
            await self._process(claim)
        return True

    async def _process(self, claim: VideoClaim) -> None:
        try:
            async with asyncio.timeout(self.timeout):
                result = await run_with_lease(
                    self._run_analysis(claim), partial(self._renew, claim)
                )
        except TimeoutError:
            await self._finish(
                claim, error="Обработка заняла слишком много времени. Попробуйте снова."
            )
        except AnalysisFailed as exc:
            await self._finish(claim, error=str(exc))
        except LeaseLost:
            return
        else:
            await self._finish(claim, result=result)

    async def _renew(self, claim: VideoClaim) -> bool:
        async with self.uow_factory() as uow:
            renewed = await uow.processing_queue.renew(claim, LEASE)
            await uow.commit()
        return renewed

    async def _run_analysis(self, claim: VideoClaim) -> ProcessingResult:
        async def report_stage(stage: ProcessingStage) -> None:
            async with self.uow_factory() as uow:
                video = await uow.processing_queue.lock_claimed_video(claim)
                if video is None:
                    raise LeaseLost
                video.set_processing_stage(stage)
                await uow.videos.save(video)
                await uow.commit()

        async def load_transcript() -> list[TranscriptSegment]:
            async with self.uow_factory() as uow:
                return await uow.transcripts.list_for_video(claim.video.id)

        async def save_transcript(segments: Sequence[TranscriptSegment]) -> None:
            async with self.uow_factory() as uow:
                if await uow.processing_queue.lock_claimed_video(claim) is None:
                    raise LeaseLost
                await uow.transcripts.delete_for_video(claim.video.id)
                await uow.transcripts.add_many(segments)
                await uow.commit()

        hooks = ProcessingHooks(report_stage, load_transcript, save_transcript)
        try:
            return await self.analyze(claim.video, hooks)
        except (AnalysisFailed, LeaseLost, TimeoutError):
            raise
        except Exception as exc:
            logger.warning("Video processing failed for %s: %s", claim.video.id, type(exc).__name__)
            raise AnalysisFailed("Не удалось обработать видео. Попробуйте снова.") from None

    async def _finish(
        self,
        claim: VideoClaim,
        *,
        result: ProcessingResult | None = None,
        error: str = "",
    ) -> None:
        async with self.uow_factory() as uow:
            video = await uow.processing_queue.lock_claimed_video(claim)
            if video is None:
                return
            if result is None:
                video.fail_processing(error)
            else:
                # Every scored moment is kept; each user's threshold filters on reading.
                if result.segments:
                    await uow.transcripts.delete_for_video(video.id)
                    await uow.transcripts.add_many(result.segments)
                await uow.highlights.add_many(result.highlights)
                video.complete_processing(has_highlights=bool(result.highlights))
            await uow.videos.save(video)
            await uow.processing_queue.reset(video.id)
            await uow.commit()
