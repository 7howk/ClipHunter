"""Project (folder) routes and adding videos to a project."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from cliphunter.application.dto import (
    CreateVideoInput,
    ImportVideoInput,
    ProjectInput,
    ProjectOutput,
    ProjectPage,
    VideoOutput,
    VideoPage,
)
from cliphunter.application.projects import (
    CreateProject,
    DeleteProject,
    GetProject,
    ListProjects,
    RenameProject,
)
from cliphunter.application.videos import CreateVideo, ImportVideo, ListVideos
from cliphunter.presentation.http.dependencies import CurrentUser, Transaction

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectOutput, status_code=201, summary="Создать проект")
async def create_project(
    data: ProjectInput, user: CurrentUser, uow: Transaction, response: Response
) -> ProjectOutput:
    result = await CreateProject(uow).execute(user.id, data)
    response.headers["Location"] = f"/api/v1/projects/{result.id}"
    return result


@router.get("", response_model=ProjectPage, summary="Мои проекты")
async def list_projects(
    user: CurrentUser,
    uow: Transaction,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectPage:
    return await ListProjects(uow).execute(user.id, limit=limit, offset=offset)


@router.get("/{project_id}", response_model=ProjectOutput, summary="Получить проект")
async def get_project(project_id: UUID, user: CurrentUser, uow: Transaction) -> ProjectOutput:
    return await GetProject(uow).execute(user.id, project_id)


@router.patch("/{project_id}", response_model=ProjectOutput, summary="Переименовать проект")
async def rename_project(
    project_id: UUID, data: ProjectInput, user: CurrentUser, uow: Transaction
) -> ProjectOutput:
    return await RenameProject(uow).execute(user.id, project_id, data)


@router.delete("/{project_id}", status_code=204, summary="Удалить проект со всеми видео")
async def delete_project(project_id: UUID, user: CurrentUser, uow: Transaction) -> Response:
    await DeleteProject(uow).execute(user.id, project_id)
    return Response(status_code=204)


@router.get("/{project_id}/videos", response_model=VideoPage, summary="Видео проекта")
async def list_videos(
    project_id: UUID,
    user: CurrentUser,
    uow: Transaction,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VideoPage:
    return await ListVideos(uow).execute(user.id, project_id, limit=limit, offset=offset)


@router.post(
    "/{project_id}/videos",
    response_model=VideoOutput,
    status_code=201,
    summary="Добавить видео для загрузки файла",
)
async def create_video(
    project_id: UUID,
    data: CreateVideoInput,
    user: CurrentUser,
    uow: Transaction,
    response: Response,
) -> VideoOutput:
    result = await CreateVideo(uow).execute(user.id, project_id, data)
    response.headers["Location"] = f"/api/v1/videos/{result.id}"
    return result


@router.post(
    "/{project_id}/videos/import",
    response_model=VideoOutput,
    status_code=202,
    summary="Добавить видео по ссылке",
    description=(
        "Worker скачивает видео (YouTube, Twitch, VK Видео, Rutube, Kick и другие сайты, "
        "которые поддерживает yt-dlp), сохраняет его и сам запускает анализ."
    ),
)
async def import_video(
    project_id: UUID,
    data: ImportVideoInput,
    user: CurrentUser,
    uow: Transaction,
    response: Response,
) -> VideoOutput:
    result = await ImportVideo(uow).execute(user.id, project_id, data)
    response.headers["Location"] = f"/api/v1/videos/{result.id}"
    return result
