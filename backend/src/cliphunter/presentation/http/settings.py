"""The signed-in user's own settings."""

from fastapi import APIRouter

from cliphunter.application.auth import GetSettings, UpdateSettings
from cliphunter.application.dto import UserSettings
from cliphunter.presentation.http.dependencies import CurrentUser, Transaction

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=UserSettings, summary="Мои настройки")
async def get_settings(user: CurrentUser, uow: Transaction) -> UserSettings:
    return await GetSettings(uow).execute(user.id)


@router.patch(
    "",
    response_model=UserSettings,
    summary="Изменить настройки",
    description="min_score — порог интересности моментов от 0 до 100.",
)
async def update_settings(data: UserSettings, user: CurrentUser, uow: Transaction) -> UserSettings:
    return await UpdateSettings(uow).execute(user.id, data)
