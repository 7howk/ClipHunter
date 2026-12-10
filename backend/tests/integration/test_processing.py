"""Video processing against a migrated disposable PostgreSQL database."""

import asyncio
import os
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from cliphunter.application.highlights import GetHighlight, ListVideoHighlights
from cliphunter.application.leases import MAX_ATTEMPTS
from cliphunter.application.processing import (
    ProcessingHooks,
    ProcessingResult,
    StartVideoProcessing,
    VideoProcessingWorker,
)
from cliphunter.application.videos import GetVideoStatus
from cliphunter.domain.entities import (
    GeneratedClip,
    Highlight,
    ProcessingStage,
    TranscriptSegment,
    Video,
)
from cliphunter.domain.errors import Conflict, NotFound
from cliphunter.infrastructure.database.models import (
    StorageDeletionModel,
    TranscriptSegmentModel,
    VideoModel,
)
from cliphunter.infrastructure.database.uow import SqlAlchemyUnitOfWork
from tests.integration.accounts import OWNER_ID, PROJECT, add_owner, remove_owner

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture
async def database() -> AsyncIterator[
    tuple[AsyncEngine, Callable[[], SqlAlchemyUnitOfWork], Video]
]:
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    def new_uow() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessions)

    video = Video(project_id=PROJECT.id, title="Processing integration")
    video.attach_video(filename="demo.mp4", storage_key=f"test/{video.id}", size=10, duration=40)
    try:
        async with new_uow() as uow:
            await add_owner(uow)
            await uow.videos.add(video)
            await uow.commit()
        yield engine, new_uow, video
    finally:
        async with engine.begin() as connection:
            await connection.execute(delete(VideoModel).where(VideoModel.id == video.id))
        await remove_owner(engine)
        async with engine.begin() as connection:
            await connection.execute(
                delete(StorageDeletionModel).where(
                    StorageDeletionModel.storage_key.startswith(f"videos/{video.id}/")
                )
            )
        await engine.dispose()


Database = tuple[AsyncEngine, Callable[[], SqlAlchemyUnitOfWork], Video]


def sample_highlights(video: Video) -> list[Highlight]:
    return [
        Highlight(
            video_id=video.id,
            start_time=1,
            end_time=2,
            score=score,
            category="funny",
            title="Тестовый хайлайт",
            description="Описание",
            reason="Причина",
        )
        for score in (72, 86)
    ]


@pytest.mark.parametrize(("min_score", "expected_scores"), [(60, [86, 72]), (86, [86]), (100, [])])
async def test_retry_clears_results_and_publishes_filtered_highlights(
    database: Database, min_score: int, expected_scores: list[int]
) -> None:
    engine, new_uow, video = database
    stale_highlight = sample_highlights(video)[0]
    stale_clip = GeneratedClip(video_id=video.id, highlight_id=stale_highlight.id)
    stale_segment = TranscriptSegment(video_id=video.id, start_time=0, end_time=1, text="Old")
    video.start_processing()
    video.fail_processing("Старая ошибка")
    async with new_uow() as uow:
        await uow.videos.save(video)
        await uow.transcripts.add_many([stale_segment])
        await uow.highlights.add_many([stale_highlight])
        await uow.clips.add(stale_clip)
        await uow.commit()
    async with new_uow() as uow:
        assert await uow.clips.get(stale_clip.id) == stale_clip

    assert (
        await StartVideoProcessing(new_uow()).execute(OWNER_ID, video.id)
    ).status == "processing"
    status = await GetVideoStatus(new_uow()).execute(OWNER_ID, video.id)
    assert status.error is None and status.stage is None
    with pytest.raises(Conflict):
        await StartVideoProcessing(new_uow()).execute(OWNER_ID, video.id)
    with pytest.raises(NotFound):
        await GetHighlight(new_uow()).execute(OWNER_ID, stale_highlight.id)
    # The transcript survives a retry so speech quota is not spent twice.
    async with engine.connect() as connection:
        assert (
            await connection.scalar(
                select(TranscriptSegmentModel.id).where(
                    TranscriptSegmentModel.id == stale_segment.id
                )
            )
            == stale_segment.id
        )
    assert (
        await ListVideoHighlights(new_uow()).execute(OWNER_ID, video.id, min_score=min_score)
    ).items == []

    async def analyze(claimed: Video, hooks: ProcessingHooks) -> ProcessingResult:
        report_stage = hooks.report_stage
        assert [segment.id for segment in await hooks.load_transcript()] == [stale_segment.id]
        status = await GetVideoStatus(new_uow()).execute(OWNER_ID, claimed.id)
        assert status.status == "processing" and status.stage == "extracting_audio"
        await report_stage(ProcessingStage.TRANSCRIBING)
        status = await GetVideoStatus(new_uow()).execute(OWNER_ID, claimed.id)
        assert status.stage == "transcribing"
        await report_stage(ProcessingStage.ANALYZING)
        status = await GetVideoStatus(new_uow()).execute(OWNER_ID, claimed.id)
        assert status.status == "processing" and status.stage == "analyzing"
        return ProcessingResult(highlights=sample_highlights(claimed))

    worker = VideoProcessingWorker(new_uow, analyze, timeout=10)
    assert await worker.run_once()
    status = await GetVideoStatus(new_uow()).execute(OWNER_ID, video.id)
    # Every moment is stored; the threshold only filters the list.
    assert status.status == "completed"
    assert status.stage is None and status.error is None
    highlights = await ListVideoHighlights(new_uow()).execute(
        OWNER_ID, video.id, min_score=min_score
    )
    assert highlights.min_score == min_score
    assert [item.score for item in highlights.items] == expected_scores
    for item in highlights.items:
        assert item == await GetHighlight(new_uow()).execute(OWNER_ID, item.id)
    with pytest.raises(Conflict):
        await StartVideoProcessing(new_uow()).execute(OWNER_ID, video.id)


async def expire_video_lease(engine: AsyncEngine, video_id: UUID, **values: int) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(VideoModel)
            .where(VideoModel.id == video_id)
            .values(processing_lease_until=func.now(), **values)
        )


async def test_worker_claim_is_exclusive_and_recovers_after_expiry(database: Database) -> None:
    engine, new_uow, video = database
    await StartVideoProcessing(new_uow()).execute(OWNER_ID, video.id)
    lease = timedelta(seconds=30)
    async with new_uow() as first:
        claim = await first.processing_queue.claim(lease)
        assert claim is not None and claim.video.id == video.id and claim.attempt == 1
        async with new_uow() as second:
            assert await asyncio.wait_for(second.processing_queue.claim(lease), timeout=2) is None
        await first.commit()
    async with new_uow() as uow:
        assert await uow.processing_queue.claim(lease) is None
        assert await uow.processing_queue.renew(claim, lease)
        await uow.commit()

    await expire_video_lease(engine, video.id)
    async with new_uow() as uow:
        reclaimed = await uow.processing_queue.claim(lease)
        assert reclaimed is not None and reclaimed.attempt == 2 and reclaimed.token != claim.token
        await uow.commit()
    async with new_uow() as uow:
        assert await uow.processing_queue.lock_claimed_video(claim) is None
        assert not await uow.processing_queue.renew(claim, lease)
        assert await uow.processing_queue.lock_claimed_video(reclaimed) is not None

    await expire_video_lease(engine, video.id, processing_attempts=MAX_ATTEMPTS)

    async def unexpected_analysis(_: Video, __: ProcessingHooks) -> ProcessingResult:
        pytest.fail("A video with no attempts left must not be analyzed")

    worker = VideoProcessingWorker(new_uow, unexpected_analysis, timeout=10)
    assert await worker.run_once()
    state = await GetVideoStatus(new_uow()).execute(OWNER_ID, video.id)
    assert state.status == "failed" and state.error == (
        "Обработка прерывалась несколько раз. Запустите её снова."
    )
    assert not await worker.run_once()


@pytest.mark.parametrize("timed_out", [False, True])
async def test_worker_saves_safe_errors(database: Database, timed_out: bool) -> None:
    _, new_uow, video = database
    await StartVideoProcessing(new_uow()).execute(OWNER_ID, video.id)

    async def broken_analysis(_: Video, __: ProcessingHooks) -> ProcessingResult:
        if timed_out:
            await asyncio.sleep(60)
        raise RuntimeError("Leaked internal error /var/private/debug.txt")

    worker = VideoProcessingWorker(new_uow, broken_analysis, timeout=0.1)
    assert await worker.run_once()
    state = await GetVideoStatus(new_uow()).execute(OWNER_ID, video.id)
    expected = (
        "Обработка заняла слишком много времени. Попробуйте снова."
        if timed_out
        else "Не удалось обработать видео. Попробуйте снова."
    )
    assert state.status == "failed" and state.error == expected and state.stage is None
