"""Thin video HTTP routes; use cases own application behavior."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from cliphunter.application.dto import HighlightList, VideoOutput, VideoSource, VideoStatusOutput
from cliphunter.application.highlights import ListVideoHighlights
from cliphunter.application.interfaces import ObjectStorage
from cliphunter.application.processing import StartVideoProcessing
from cliphunter.application.upload import UploadInput, UploadVideo
from cliphunter.application.videos import DeleteVideo, GetVideo, GetVideoSource, GetVideoStatus
from cliphunter.presentation.http.dependencies import (
    CurrentUser,
    Transaction,
    get_storage,
    get_upload_video,
)

router = APIRouter(prefix="/videos", tags=["videos"])


@router.get("/{video_id}", response_model=VideoOutput, summary="Получить видео")
async def get_video(video_id: UUID, user: CurrentUser, uow: Transaction) -> VideoOutput:
    return await GetVideo(uow).execute(user.id, video_id)


@router.delete("/{video_id}", status_code=204, summary="Удалить видео и его файлы")
async def delete_video(video_id: UUID, user: CurrentUser, uow: Transaction) -> Response:
    await DeleteVideo(uow).execute(user.id, video_id)
    return Response(status_code=204)


@router.get(
    "/{video_id}/status",
    response_model=VideoStatusOutput,
    response_model_exclude_none=True,
    summary="Получить статус",
)
async def get_video_status(
    video_id: UUID, user: CurrentUser, uow: Transaction
) -> VideoStatusOutput:
    return await GetVideoStatus(uow).execute(user.id, video_id)


@router.post(
    "/{video_id}/process",
    response_model=VideoOutput,
    status_code=202,
    summary="Поставить видео в очередь на обработку",
    description="Для неудачного импорта по ссылке повторяет скачивание.",
)
async def start_processing(video_id: UUID, user: CurrentUser, uow: Transaction) -> VideoOutput:
    return await StartVideoProcessing(uow).execute(user.id, video_id)


@router.get(
    "/{video_id}/highlights",
    response_model=HighlightList,
    summary="Получить хайлайты видео",
    description="Без min_score применяется порог из настроек пользователя.",
)
async def list_video_highlights(
    video_id: UUID,
    user: CurrentUser,
    uow: Transaction,
    min_score: Annotated[int | None, Query(ge=0, le=100)] = None,
) -> HighlightList:
    return await ListVideoHighlights(uow).execute(user.id, video_id, min_score=min_score)


@router.post(
    "/{video_id}/upload",
    response_model=VideoOutput,
    summary="Загрузить исходное видео",
    description=(
        "Тело — двоичные данные видео (не multipart). Имя передаётся в filename; "
        "Content-Type должен соответствовать расширению."
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in (
                    "video/mp4",
                    "video/x-m4v",
                    "video/quicktime",
                    "video/x-matroska",
                    "video/webm",
                )
            },
        }
    },
)
async def upload_video(
    video_id: UUID,
    request: Request,
    user: CurrentUser,
    use_case: Annotated[UploadVideo, Depends(get_upload_video)],
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    content_type: Annotated[str, Header()] = "application/octet-stream",
    content_length: Annotated[int | None, Header(ge=0)] = None,
) -> VideoOutput:
    data = UploadInput(
        filename=filename,
        content_type=content_type.split(";", 1)[0].strip().lower(),
        expected_size=content_length,
    )
    return await use_case.execute(user.id, video_id, data, request.stream())


@router.get(
    "/{video_id}/source",
    response_model=VideoSource,
    summary="Ссылка на исходник для плеера",
    description="Подписанная ссылка на 6 часов с поддержкой перемотки. Без файла — 409.",
)
async def get_video_source(
    video_id: UUID,
    user: CurrentUser,
    uow: Transaction,
    storage: Annotated[ObjectStorage | None, Depends(get_storage)],
) -> VideoSource:
    return await GetVideoSource(uow, storage).execute(user.id, video_id)
