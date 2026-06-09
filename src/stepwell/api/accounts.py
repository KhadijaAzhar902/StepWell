"""Signing in and managing teams."""

from fastapi import APIRouter, Request, Response

from ..accounts.service import SESSION
from . import schemas as s
from .access import COOKIE, AccountsDep, SignedIn

router = APIRouter(prefix="/v1", tags=["accounts"])


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=request.app.state.secure_cookies,
    )


@router.post("/sign-up", status_code=204)
async def sign_up(
    body: s.SignUpIn, request: Request, response: Response, accounts: AccountsDep
) -> None:
    token = await accounts.sign_up(**body.model_dump(), address=_address(request))
    _set_cookie(request, response, token)


@router.post("/sign-in", status_code=204)
async def sign_in(
    body: s.SignInIn, request: Request, response: Response, accounts: AccountsDep
) -> None:
    token = await accounts.sign_in(**body.model_dump(), address=_address(request))
    _set_cookie(request, response, token)


@router.post("/sign-out", status_code=204)
async def sign_out(request: Request, response: Response, accounts: AccountsDep) -> None:
    if token := request.cookies.get(COOKIE):
        await accounts.sign_out(token)
    response.delete_cookie(COOKIE)


@router.get("/me")
async def me(user: SignedIn, accounts: AccountsDep) -> s.MeOut:
    teams = await accounts.teams(user.id)
    return s.MeOut(
        email=user.email,
        name=user.name,
        teams=[s.TeamOut(id=team.id, name=team.name, role=role) for team, role in teams],
    )


@router.post("/me/password", status_code=204)
async def change_password(
    body: s.PasswordIn,
    user: SignedIn,
    request: Request,
    response: Response,
    accounts: AccountsDep,
) -> None:
    token = await accounts.change_password(user.id, old=body.old, new=body.new)
    _set_cookie(request, response, token)
