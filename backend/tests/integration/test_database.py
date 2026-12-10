"""Run against a migrated disposable PostgreSQL database, never SQLite."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import delete, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cliphunter.domain.entities import Video
from cliphunter.domain.errors import Conflict
from cliphunter.infrastructure.database.models import HighlightModel, VideoModel
from cliphunter.infrastructure.database.uow import SqlAlchemyUnitOfWork
from tests.integration.accounts import OWNER_ID, PROJECT, add_owner, remove_owner

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture
def database_url() -> str:
    value = os.getenv("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to a migrated disposable PostgreSQL database")
    return value


async def test_repository_commit_reload_and_rollback(database_url: str) -> None:
    engine = create_async_engine(database_url)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        sessions = async_sessionmaker(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        video = Video(project_id=PROJECT.id, title="Repository integration")
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            await add_owner(uow)
            await uow.videos.add(video)
            await uow.commit()
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            loaded = await uow.videos.get(video.id)
            assert loaded == video
            assert await uow.videos.get(video.id, owner_id=OWNER_ID) == video
            assert await uow.videos.get(video.id, owner_id=uuid4()) is None
            videos, total = await uow.videos.list(project_id=PROJECT.id, limit=100, offset=0)
            assert [p.id for p in videos] == [video.id] and total == 1
            summary = await uow.projects.get(PROJECT.id, owner_id=OWNER_ID)
            assert summary is not None and summary.video_count == 1
            assert await uow.projects.get(PROJECT.id, owner_id=uuid4()) is None
        uncommitted = Video(project_id=PROJECT.id, title="Must roll back")
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            await uow.videos.add(uncommitted)
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            assert await uow.videos.get(uncommitted.id) is None
        await transaction.rollback()
    await engine.dispose()


async def test_concurrent_upload_lock_returns_conflict(database_url: str) -> None:
    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    video = Video(project_id=PROJECT.id, title="Concurrent upload test")
    try:
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            await add_owner(uow)
            await uow.videos.add(video)
            await uow.commit()
        async with SqlAlchemyUnitOfWork(sessions) as first:
            assert await first.videos.get(video.id, for_update=True) is not None
            async with SqlAlchemyUnitOfWork(sessions) as second:
                with pytest.raises(Conflict):
                    await second.videos.get(video.id, for_update=True)
    finally:
        async with engine.begin() as connection:
            await connection.execute(delete(VideoModel).where(VideoModel.id == video.id))
        await remove_owner(engine)
        await engine.dispose()


async def test_constraints_and_cascading_delete(database_url: str) -> None:
    engine = create_async_engine(database_url)
    video = Video(project_id=PROJECT.id, title="Constraint integration")
    async with engine.connect() as connection:
        transaction = await connection.begin()
        sessions = async_sessionmaker(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            await add_owner(uow)
            await uow.commit()
        await connection.execute(insert(VideoModel).values(**vars(video)))
        async with connection.begin_nested() as savepoint:
            with pytest.raises(IntegrityError):
                await connection.execute(
                    insert(HighlightModel).values(
                        id=uuid4(),
                        video_id=video.id,
                        start_time=0,
                        end_time=1,
                        score=101,
                        category="test",
                        title="test",
                        description="",
                        reason="",
                    )
                )
            await savepoint.rollback()
        highlight_id = uuid4()
        await connection.execute(
            insert(HighlightModel).values(
                id=highlight_id,
                video_id=video.id,
                start_time=0,
                end_time=1,
                score=80,
                category="test",
                title="test",
                description="",
                reason="",
            )
        )
        await connection.execute(delete(VideoModel).where(VideoModel.id == video.id))
        from sqlalchemy import select

        assert (
            await connection.execute(
                select(HighlightModel.id).where(HighlightModel.id == highlight_id)
            )
        ).first() is None
        await transaction.rollback()
    await engine.dispose()


async def test_project_delete_conflicts_with_running_upload(database_url: str) -> None:
    from cliphunter.application.projects import DeleteProject

    engine = create_async_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    video = Video(project_id=PROJECT.id, title="Uploading")
    try:
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            await add_owner(uow)
            await uow.videos.add(video)
            await uow.commit()
        async with SqlAlchemyUnitOfWork(sessions) as upload:
            # An upload keeps its video locked until the file is stored.
            assert await upload.videos.get(video.id, for_update=True) is not None
            with pytest.raises(Conflict):
                await DeleteProject(SqlAlchemyUnitOfWork(sessions)).execute(OWNER_ID, PROJECT.id)
        await DeleteProject(SqlAlchemyUnitOfWork(sessions)).execute(OWNER_ID, PROJECT.id)
        async with SqlAlchemyUnitOfWork(sessions) as uow:
            assert await uow.videos.get(video.id) is None
    finally:
        await remove_owner(engine)
        await engine.dispose()
