"""Read highlights through the application's video and highlight repositories."""

from uuid import UUID

from cliphunter.application.dto import HighlightList, HighlightOutput
from cliphunter.application.interfaces import UnitOfWork
from cliphunter.application.videos import require_video
from cliphunter.domain.entities import DEFAULT_MIN_SCORE, Highlight, VideoStatus
from cliphunter.domain.errors import NotFound


async def require_highlight(uow: UnitOfWork, highlight_id: UUID, owner_id: UUID) -> Highlight:
    highlight = await uow.highlights.get(highlight_id)
    if highlight is None or await uow.videos.get(highlight.video_id, owner_id=owner_id) is None:
        raise NotFound("Хайлайт не найден")
    return highlight


class ListVideoHighlights:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(
        self, owner_id: UUID, video_id: UUID, *, min_score: int | None = None
    ) -> HighlightList:
        """Filter by the given threshold, or by the owner's saved one."""
        async with self.uow:
            video = await require_video(self.uow, video_id, owner_id)
            if min_score is None:
                owner = await self.uow.users.get(owner_id)
                min_score = owner.min_score if owner is not None else DEFAULT_MIN_SCORE
            if video.status != VideoStatus.COMPLETED:
                return HighlightList(items=[], min_score=min_score)
            highlights = await self.uow.highlights.list_for_video(video_id, min_score=min_score)
        return HighlightList(
            items=[HighlightOutput.model_validate(item) for item in highlights],
            min_score=min_score,
        )


class GetHighlight:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, highlight_id: UUID) -> HighlightOutput:
        async with self.uow:
            highlight = await require_highlight(self.uow, highlight_id, owner_id)
        return HighlightOutput.model_validate(highlight)
