"""Resolve application ports from the composition root."""

from typing import Annotated

from fastapi import Depends, Request

from cliphunter.application.auth import AuthenticateUser
from cliphunter.application.dto import UserOutput
from cliphunter.application.interfaces import ObjectStorage, UnitOfWork
from cliphunter.application.upload import UploadVideo
from cliphunter.domain.errors import ServiceUnavailable

SESSION_COOKIE = "cliphunter_session"


def get_uow(request: Request) -> UnitOfWork:
    factory = request.app.state.uow_factory
    if factory is None:
        raise ServiceUnavailable("База данных не настроена")
    result: UnitOfWork = factory()
    return result


Transaction = Annotated[UnitOfWork, Depends(get_uow)]


async def get_current_user(request: Request) -> UserOutput:
    return await AuthenticateUser(get_uow(request)).execute(request.cookies.get(SESSION_COOKIE))


CurrentUser = Annotated[UserOutput, Depends(get_current_user)]


def get_highlight_min_score(request: Request) -> int:
    score: int = request.app.state.settings.highlight_min_score
    return score


def get_storage(request: Request) -> ObjectStorage | None:
    storage: ObjectStorage | None = request.app.state.storage
    return storage


def get_upload_video(request: Request) -> UploadVideo:
    storage = get_storage(request)
    if storage is None:
        raise ServiceUnavailable("Объектное хранилище не настроено")
    return UploadVideo(
        get_uow(request),
        request.app.state.upload_buffer,
        request.app.state.video_inspector,
        storage,
        timeout=request.app.state.settings.upload_timeout_seconds,
    )
