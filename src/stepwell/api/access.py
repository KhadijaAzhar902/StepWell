"""Who is asking, and whether they may."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..accounts.keys import find_key
from ..accounts.models import Role, User
from ..accounts.service import Accounts
from ..engine.models import KeyScope
from ..engine.service import Engine

COOKIE = "stepwell_session"
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Caller:
    """A person or program, acting for one team."""

    team_id: uuid.UUID
    name: str


def _within_limit(request: Request, team_id: uuid.UUID) -> uuid.UUID:
    if not request.app.state.rate_limit.allows(team_id):
        raise HTTPException(429, "Too many requests. Slow down a little.", {"Retry-After": "1"})
    return team_id


def get_engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def get_accounts(request: Request) -> Accounts:
    accounts: Accounts = request.app.state.accounts
    return accounts


async def signed_in(request: Request, accounts: Annotated[Accounts, Depends(get_accounts)]) -> User:
    # Another site can make a browser send the cookie, but not this header.
    if request.method != "GET" and "x-stepwell" not in request.headers:
        raise HTTPException(403, "The X-Stepwell header is missing.")
    token = request.cookies.get(COOKIE)
    user = await accounts.find_user(token) if token else None
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


async def _worker(
    request: Request, sent: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Caller:
    return await _from_key(request, sent, KeyScope.WORKER)


def _person(needed: Role, *, keys: bool) -> Callable[..., Awaitable[Caller]]:
    async def check(
        request: Request,
        accounts: Annotated[Accounts, Depends(get_accounts)],
        sent: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
        stepwell_team: Annotated[uuid.UUID | None, Header()] = None,
    ) -> Caller:
        if sent is not None:
            if not keys:
                raise HTTPException(403, "Only a signed-in admin can do this.")
            return await _from_key(request, sent, KeyScope.MANAGE)
        user = await signed_in(request, accounts)
        role = await accounts.role(stepwell_team, user.id) if stepwell_team else None
        if stepwell_team is None or role is None:
            raise HTTPException(404, "Team not found.")
        if not role.includes(needed):
            raise HTTPException(403, f"This needs the {needed} role.")
        return Caller(_within_limit(request, stepwell_team), user.email)

    return check


async def _from_key(
    request: Request, sent: HTTPAuthorizationCredentials | None, scope: KeyScope
) -> Caller:
    key = await find_key(request.app.state.sessions, sent.credentials) if sent else None
    if key is None:
        raise HTTPException(401, "A valid API key is required.", {"WWW-Authenticate": "Bearer"})
    if key.scope != scope:
        raise HTTPException(403, f"This needs a key with the {scope} scope.")
    return Caller(_within_limit(request, key.team_id), f"key: {key.name}")


type EngineDep = Annotated[Engine, Depends(get_engine)]
type AccountsDep = Annotated[Accounts, Depends(get_accounts)]
type SignedIn = Annotated[User, Depends(signed_in)]
type Worker = Annotated[Caller, Depends(_worker)]
type Viewer = Annotated[Caller, Depends(_person(Role.VIEWER, keys=True))]
type Approver = Annotated[Caller, Depends(_person(Role.APPROVER, keys=True))]
type Admin = Annotated[Caller, Depends(_person(Role.ADMIN, keys=False))]
