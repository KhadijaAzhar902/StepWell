"""Signing in and managing teams."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from .. import audit, usage
from ..accounts import keys, settings
from ..accounts.models import Role
from ..accounts.service import SESSION
from ..engine.models import ApiKey, Team
from . import schemas as s
from .access import COOKIE, AccountsDep, Admin, SignedIn, Viewer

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


@router.post("/teams", status_code=201)
async def create_team(body: s.TeamIn, user: SignedIn, accounts: AccountsDep) -> s.TeamOut:
    team = await accounts.create_team(user.id, user.email, body.name)
    return s.TeamOut(id=team.id, name=team.name, role=Role.ADMIN)


@router.get("/members")
async def members(caller: Viewer, accounts: AccountsDep) -> list[s.MemberOut]:
    return [
        s.MemberOut(id=user.id, name=user.name, email=user.email, role=role)
        for user, role in await accounts.members(caller.team_id)
    ]


@router.put("/members/{user_id}", status_code=204)
async def change_role(
    user_id: uuid.UUID, body: s.RoleIn, caller: Admin, accounts: AccountsDep
) -> None:
    await accounts.change_role(caller.team_id, user_id, body.role, by=caller.name)


@router.delete("/members/{user_id}", status_code=204)
async def remove_member(user_id: uuid.UUID, caller: Admin, accounts: AccountsDep) -> None:
    await accounts.change_role(caller.team_id, user_id, None, by=caller.name)


@router.get("/invitations", response_model=list[s.InvitationOut])
async def invitations(caller: Admin, accounts: AccountsDep) -> object:
    return await accounts.invitations(caller.team_id)


@router.post("/invitations", status_code=201)
async def invite(body: s.InvitationIn, caller: Admin, accounts: AccountsDep) -> s.NewInvitationOut:
    invitation, token = await accounts.invite(
        caller.team_id, email=body.email, role=body.role, by=caller.name
    )
    shown = s.InvitationOut.model_validate(invitation).model_dump()
    return s.NewInvitationOut(**shown, token=token)


@router.delete("/invitations/{invitation_id}", status_code=204)
async def withdraw_invitation(
    invitation_id: uuid.UUID, caller: Admin, accounts: AccountsDep
) -> None:
    await accounts.withdraw_invitation(caller.team_id, invitation_id, by=caller.name)


@router.post("/invitations/look-up")
async def look_up_invitation(body: s.TokenIn, accounts: AccountsDep) -> s.InvitedToOut:
    team, invitation = await accounts.look_up_invitation(body.token)
    return s.InvitedToOut(team=team.name, email=invitation.email, role=Role(invitation.role))


@router.post("/invitations/accept", status_code=204)
async def accept_invitation(body: s.TokenIn, user: SignedIn, accounts: AccountsDep) -> None:
    await accounts.accept_invitation(user.id, user.email, body.token)


@router.get("/keys", response_model=list[s.KeyOut])
async def list_keys(caller: Admin, request: Request) -> list[ApiKey]:
    return await keys.list_keys(request.app.state.sessions, caller.team_id)


@router.post("/keys", status_code=201)
async def create_key(body: s.KeyIn, caller: Admin, request: Request) -> s.NewKeyOut:
    key, secret = await keys.create_key(
        request.app.state.sessions, caller.team_id, body.name, body.scope, by=caller.name
    )
    return s.NewKeyOut(**s.KeyOut.model_validate(key).model_dump(), secret=secret)


@router.delete("/keys/{key_id}", status_code=204)
async def revoke_key(key_id: uuid.UUID, caller: Admin, request: Request) -> None:
    await keys.revoke_key(request.app.state.sessions, caller.team_id, key_id, by=caller.name)


@router.get("/audit", response_model=list[s.AuditOut])
async def audit_log(
    caller: Admin,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    before: uuid.UUID | None = None,
) -> list[audit.AuditEntry]:
    return await audit.recent(
        request.app.state.sessions, caller.team_id, limit=limit, before=before
    )


@router.get("/usage", response_model=s.MonthOut)
async def this_month(caller: Viewer, request: Request) -> usage.Month:
    return await usage.this_month(request.app.state.sessions, caller.team_id)


@router.get("/settings")
async def get_settings(caller: Viewer, request: Request) -> s.SettingsOut:
    return _settings(await settings.get(request.app.state.sessions, caller.team_id))


@router.patch("/settings")
async def change_settings(body: s.SettingsIn, caller: Admin, request: Request) -> s.SettingsOut:
    changes = body.model_dump(exclude_unset=True)
    return _settings(
        await settings.change(request.app.state.sessions, caller.team_id, changes, by=caller.name)
    )


def _settings(team: Team) -> s.SettingsOut:
    return s.SettingsOut(
        name=team.name,
        monthly_token_limit=team.monthly_token_limit,
        retention_days=team.retention_days,
        slack_connected=team.slack_webhook is not None,
    )
