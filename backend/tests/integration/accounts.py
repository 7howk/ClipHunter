"""An owner and project for integration fixtures; deleting the user cascades to videos."""

from uuid import uuid4

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine

from cliphunter.application.interfaces import UnitOfWork
from cliphunter.domain.entities import Project, User
from cliphunter.infrastructure.database.models import UserModel

OWNER_ID = uuid4()
PROJECT = Project(owner_id=OWNER_ID, title="Integration project")


async def add_owner(uow: UnitOfWork) -> None:
    user = User(id=OWNER_ID, username=f"it_{uuid4().hex[:20]}", password_hash="unused")
    await uow.users.add(user)
    await uow.projects.add(Project(id=PROJECT.id, owner_id=OWNER_ID, title=PROJECT.title))


async def remove_owner(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(delete(UserModel).where(UserModel.id == OWNER_ID))
