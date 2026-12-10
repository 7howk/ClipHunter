"""PostgreSQL queues over video rows in one status, with expiring ownership tokens."""

from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cliphunter.domain.entities import Video, VideoStatus
from cliphunter.domain.repositories import VideoClaim
from cliphunter.infrastructure.database.models import VideoModel
from cliphunter.infrastructure.database.repositories import to_entity


def owned_by(claim: VideoClaim, status: VideoStatus) -> ColumnElement[bool]:
    return (
        (VideoModel.id == claim.video.id)
        & (VideoModel.status == status)
        & (VideoModel.processing_lease_token == claim.token)
        & (VideoModel.processing_lease_until > func.now())
    )


class SqlAlchemyVideoQueue:
    """Videos in `status` are jobs; importing and processing never overlap for one row."""

    def __init__(self, session: AsyncSession, status: VideoStatus) -> None:
        self.session = session
        self.status = status

    async def claim(self, lease: timedelta) -> VideoClaim | None:
        stmt = (
            select(VideoModel, func.now())
            .where(
                VideoModel.status == self.status,
                or_(
                    VideoModel.processing_lease_until.is_(None),
                    VideoModel.processing_lease_until <= func.now(),
                ),
            )
            .order_by(VideoModel.updated_at, VideoModel.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        row = (await self.session.execute(stmt)).one_or_none()
        if row is None:
            return None
        model, now = row
        token = uuid4()
        model.processing_lease_token = token
        model.processing_lease_until = now + lease
        model.processing_attempts += 1
        await self.session.flush()
        return VideoClaim(to_entity(model), token, model.processing_attempts)

    async def renew(self, claim: VideoClaim, lease: timedelta) -> bool:
        stmt = (
            update(VideoModel)
            .where(owned_by(claim, self.status))
            .values(processing_lease_until=func.now() + lease)
            .returning(VideoModel.id)
        )
        return await self.session.scalar(stmt) is not None

    async def lock_claimed_video(self, claim: VideoClaim) -> Video | None:
        stmt = select(VideoModel).where(owned_by(claim, self.status)).with_for_update()
        model = await self.session.scalar(stmt)
        return None if model is None else to_entity(model)

    async def reset(self, video_id: UUID) -> None:
        await self.session.execute(
            update(VideoModel)
            .where(VideoModel.id == video_id)
            .values(processing_lease_token=None, processing_lease_until=None, processing_attempts=0)
        )
