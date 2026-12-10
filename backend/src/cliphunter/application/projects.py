"""A user's projects: folders that group videos. Every query is scoped to the owner."""

import logging
from uuid import UUID

from cliphunter.application.dto import ProjectInput, ProjectOutput, ProjectPage
from cliphunter.application.interfaces import UnitOfWork
from cliphunter.domain.entities import Project
from cliphunter.domain.errors import InvalidInput, NotFound
from cliphunter.domain.repositories import ProjectSummary

logger = logging.getLogger(__name__)


def to_output(summary: ProjectSummary) -> ProjectOutput:
    project = summary.project
    return ProjectOutput(
        id=project.id,
        title=project.title,
        video_count=summary.video_count,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def require_project(
    uow: UnitOfWork, project_id: UUID, owner_id: UUID, *, for_update: bool = False
) -> ProjectSummary:
    summary = await uow.projects.get(project_id, owner_id=owner_id, for_update=for_update)
    if summary is None:
        raise NotFound("Проект не найден")
    return summary


class CreateProject:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, data: ProjectInput) -> ProjectOutput:
        project = Project(owner_id=owner_id, title=data.title)
        async with self.uow:
            await self.uow.projects.add(project)
            await self.uow.commit()
        logger.info("Project created: %s", project.id)
        return to_output(ProjectSummary(project, 0))


class GetProject:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, project_id: UUID) -> ProjectOutput:
        async with self.uow:
            return to_output(await require_project(self.uow, project_id, owner_id))


class RenameProject:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, project_id: UUID, data: ProjectInput) -> ProjectOutput:
        async with self.uow:
            summary = await require_project(self.uow, project_id, owner_id, for_update=True)
            summary.project.rename(data.title)
            await self.uow.projects.save(summary.project)
            await self.uow.commit()
        return to_output(summary)


class ListProjects:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, *, limit: int = 20, offset: int = 0) -> ProjectPage:
        if not 1 <= limit <= 100 or offset < 0:
            raise InvalidInput("Некорректные параметры пагинации")
        async with self.uow:
            items, total = await self.uow.projects.list(
                owner_id=owner_id, limit=limit, offset=offset
            )
        return ProjectPage(
            items=[to_output(item) for item in items], total=total, limit=limit, offset=offset
        )


class DeleteProject:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, owner_id: UUID, project_id: UUID) -> None:
        async with self.uow:
            await require_project(self.uow, project_id, owner_id, for_update=True)
            await self.uow.storage_cleanup.enqueue(
                await self.uow.videos.list_storage_keys(project_id)
            )
            await self.uow.projects.delete(project_id)
            await self.uow.commit()
