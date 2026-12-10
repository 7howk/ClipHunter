"""Account routes; the session token travels only in an HttpOnly cookie."""

from datetime import timedelta

from fastapi import APIRouter, Request, Response

from cliphunter.application.auth import LoginUser, LogoutUser, RegisterUser, SessionGrant
from cliphunter.application.dto import Credentials, UserOutput
from cliphunter.presentation.http.dependencies import (
    SESSION_COOKIE,
    CurrentUser,
    Transaction,
    get_uow,
)

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE_PATH = "/api"


def session_ttl(request: Request) -> timedelta:
    return timedelta(days=request.app.state.settings.session_ttl_days)


def set_session_cookie(request: Request, response: Response, grant: SessionGrant) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        grant.token,
        max_age=int(session_ttl(request).total_seconds()),
        path=COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=request.app.state.settings.session_cookie_secure,
    )


@router.post("/register", response_model=UserOutput, status_code=201, summary="Регистрация")
async def register(
    data: Credentials, uow: Transaction, request: Request, response: Response
) -> UserOutput:
    use_case = RegisterUser(
        uow, request.app.state.password_hasher, session_ttl=session_ttl(request)
    )
    grant = await use_case.execute(data)
    set_session_cookie(request, response, grant)
    return grant.user


@router.post("/login", response_model=UserOutput, summary="Вход")
async def login(
    data: Credentials, uow: Transaction, request: Request, response: Response
) -> UserOutput:
    hasher = request.app.state.password_hasher
    use_case = LoginUser(uow, hasher, session_ttl=session_ttl(request))
    grant = await use_case.execute(data)
    set_session_cookie(request, response, grant)
    return grant.user


@router.post("/logout", status_code=204, summary="Выход")
async def logout(request: Request) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await LogoutUser(get_uow(request)).execute(token)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path=COOKIE_PATH)
    return response


@router.get("/me", response_model=UserOutput, summary="Текущий пользователь")
async def me(user: CurrentUser) -> UserOutput:
    return user
