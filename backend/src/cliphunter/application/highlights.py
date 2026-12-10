"""Read highlights through the application's video and highlight repositories."""

from uuid import UUID

from cliphunter.application.dto import HighlightList, HighlightOutput
from cliphunter.application.interfaces import UnitOfWork
from cliphunter.application.videos import require_video
from cliphunter.domain.entities import Highlight, VideoStatus
from cliphunter.domain.errors import NotFound


async def require_highlight(uow: UnitOfWork, highlight_id: UUID, owner_id: UUID) -> Highlight:
    highlight = await uow.highlights.get(highlight_id)
    if highlight is None or await uow.videos.get(highlight.video_id, owner_id=owner_id) is None:
        raise NotFound("Хайлайт не найден")
    return highlight


class ListVideoHighlights:
    def __init__(self, uow: UnitOfWork, min_score: int) -> None:
        self.uow = uow
        self.min_score = min_score

    async def execute(self, owner_id: UUID, video_id: UUID) -> HighlightList:
        async with self.uow:
            video = await require_video(self.uow, video_id, owner_id)
            if video.status != VideoStatus.COMPLETED:
                return HighlightList(items=[], min_score=self.min_score)
            highlights = await self.uow.highlights.list_for_video(
                video_id, min_score=self.min_score
            )
        return HighlightList(
            items=[HighlightOutput.model_validate(item) for item in highlights],
            min_score=self.min_score,
        )


class GetHighlight:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, highlight_id: UUID) -> HighlightOutput:
        async with self.uow:
            highlight = await require_highlight(self.uow, highlight_id, owner_id)
        return HighlightOutput.model_validate(highlight)
