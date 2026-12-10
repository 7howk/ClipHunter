"""Registration, login and cookie sessions; only token hashes reach the database."""

import asyncio
import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from cliphunter.application.dto import ChangePasswordInput, Credentials, UserOutput, UserSettings
from cliphunter.application.interfaces import PasswordHasher, UnitOfWork
from cliphunter.domain.entities import User
from cliphunter.domain.errors import Conflict, InvalidCredentials, NotFound, Unauthorized

logger = logging.getLogger(__name__)
DUMMY_HASH = (
    "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class SessionGrant:
    user: UserOutput
    token: str
    expires_at: datetime


async def open_session(uow: UnitOfWork, user: User, ttl: timedelta) -> SessionGrant:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + ttl
    await uow.sessions.add(hash_token(token), user.id, expires_at)
    return SessionGrant(UserOutput.model_validate(user), token, expires_at)


class RegisterUser:
    def __init__(
        self,
        uow: UnitOfWork,
        hasher: PasswordHasher,
        *,
        session_ttl: timedelta,
        default_min_score: int = 60,
    ) -> None:
        self.uow = uow
        self.hasher = hasher
        self.session_ttl = session_ttl
        self.default_min_score = default_min_score

    async def execute(self, data: Credentials) -> SessionGrant:
        password_hash = await asyncio.to_thread(self.hasher.hash, data.password)
        user = User(
            username=data.username,
            password_hash=password_hash,
            min_score=self.default_min_score,
        )
        async with self.uow:
            if await self.uow.users.get_by_username(data.username) is not None:
                raise Conflict("Это имя уже занято")
            await self.uow.users.add(user)
            grant = await open_session(self.uow, user, self.session_ttl)
            await self.uow.commit()
        logger.info("User registered: %s", user.id)
        return grant


class LoginUser:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher, *, session_ttl: timedelta) -> None:
        self.uow = uow
        self.hasher = hasher
        self.session_ttl = session_ttl

    async def execute(self, data: Credentials) -> SessionGrant:
        async with self.uow:
            user = await self.uow.users.get_by_username(data.username)
            # Hash even for unknown names so timing does not reveal which accounts exist.
            encoded = user.password_hash if user is not None else DUMMY_HASH
            valid = await asyncio.to_thread(self.hasher.verify, data.password, encoded)
            if user is None or not valid:
                raise InvalidCredentials("Неверное имя пользователя или пароль")
            grant = await open_session(self.uow, user, self.session_ttl)
            await self.uow.commit()
        return grant


class LogoutUser:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, token: str) -> None:
        async with self.uow:
            await self.uow.sessions.delete(hash_token(token))
            await self.uow.commit()


class AuthenticateUser:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, token: str | None) -> UserOutput:
        if not token or len(token) > 128:
            raise Unauthorized("Войдите в аккаунт")
        async with self.uow:
            user = await self.uow.sessions.get_user(hash_token(token))
        if user is None:
            raise Unauthorized("Войдите в аккаунт")
        return UserOutput.model_validate(user)


async def require_user(uow: UnitOfWork, user_id: UUID) -> User:
    user = await uow.users.get(user_id)
    if user is None:
        raise NotFound("Пользователь не найден")
    return user


class GetSettings:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, user_id: UUID) -> UserSettings:
        async with self.uow:
            return UserSettings.model_validate(await require_user(self.uow, user_id))


class UpdateSettings:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow

    async def execute(self, user_id: UUID, data: UserSettings) -> UserSettings:
        async with self.uow:
            user = await require_user(self.uow, user_id)
            user.update_settings(min_score=data.min_score)
            await self.uow.users.save(user)
            await self.uow.commit()
        return UserSettings.model_validate(user)


class ChangePassword:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher) -> None:
        self.uow = uow
        self.hasher = hasher

    async def execute(self, user_id: UUID, token: str, data: ChangePasswordInput) -> None:
        """Replace the password and sign out every other session of the user."""
        async with self.uow:
            user = await require_user(self.uow, user_id)
            valid = await asyncio.to_thread(
                self.hasher.verify, data.current_password, user.password_hash
            )
            if not valid:
                raise InvalidCredentials("Текущий пароль указан неверно")
            user.change_password(await asyncio.to_thread(self.hasher.hash, data.new_password))
            await self.uow.users.save(user)
            await self.uow.sessions.delete_others(user.id, hash_token(token))
            await self.uow.commit()
