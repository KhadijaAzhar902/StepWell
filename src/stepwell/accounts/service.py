"""Signing up, signing in and managing a team."""

import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .. import audit
from ..engine.models import Team
from ..errors import ConflictError, DeniedError, NotFoundError, SlowDownError
from .keys import hash_token
from .models import Attempts, Invitation, Membership, Role, Session, User
from .passwords import Passwords

SESSION = timedelta(days=14)
_INVITATION = timedelta(days=7)
_ATTEMPT_WINDOW = timedelta(minutes=15)


class Accounts:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._passwords = Passwords()

    async def sign_up(
        self,
        *,
        email: str,
        name: str,
        password: str,
        team: str | None,
        invitation: str | None,
        address: str,
    ) -> str:
        """Create an account, then a team or a place in the team that invited them.

        Returns a session token.
        """
        await self._count_attempt(f"sign-up {address}", 20)
        email = email.lower()
        password_hash = await self._passwords.hash(password)
        async with self._sessions.begin() as db:
            user_id = await db.scalar(
                insert(User)
                .values(id=uuid.uuid7(), email=email, name=name, password_hash=password_hash)
                .on_conflict_do_nothing(index_elements=["email"])
                .returning(User.id)
            )
            if user_id is None:
                raise ConflictError("There is already an account with this email. Sign in instead.")
            if invitation:
                await _accept(db, user_id, email, invitation)
            else:
                await _create_team(db, user_id, email, team or f"{name}'s team")
            return _start_session(db, user_id)

    async def sign_in(self, *, email: str, password: str, address: str) -> str:
        """Check a password and return a session token."""
        email = email.lower()
        # The limit per account is higher, so that a stranger cannot easily lock its owner out.
        limits = {f"{address} {email}": 10, address: 50, email: 100}
        for key, limit in limits.items():
            await self._count_attempt(key, limit)
        async with self._sessions() as db:
            user = await db.scalar(select(User).where(User.email == email))
        if not await self._passwords.matches(password, user.password_hash if user else None):
            raise DeniedError("The email or password is wrong.")
        assert user is not None  # noqa: S101 - an unknown user never matches
        async with self._sessions.begin() as db:
            await db.execute(delete(Attempts).where(Attempts.key == f"{address} {email}"))
            await db.execute(
                delete(Session).where(Session.user_id == user.id, Session.expires_at <= func.now())
            )
            return _start_session(db, user.id)

    async def sign_out(self, token: str) -> None:
        async with self._sessions.begin() as db:
            await db.execute(delete(Session).where(Session.token_hash == hash_token(token)))

    async def find_user(self, token: str) -> User | None:
        async with self._sessions() as db:
            user: User | None = await db.scalar(
                select(User)
                .join(Session, Session.user_id == User.id)
                .where(Session.token_hash == hash_token(token), Session.expires_at > func.now())
            )
            return user

    async def change_password(self, user_id: uuid.UUID, *, old: str, new: str) -> str:
        """Sign out everywhere and return a new session token."""
        async with self._sessions() as db:
            user = await db.get_one(User, user_id)
        await self._count_attempt(f"password {user_id}", 10)
        if not await self._passwords.matches(old, user.password_hash):
            raise DeniedError("The current password is wrong.")
        return await self._set_password(user_id, new)

    async def reset_password(self, email: str, new: str) -> None:
        """For operators, who have already checked who is asking."""
        async with self._sessions() as db:
            user_id = await db.scalar(select(User.id).where(User.email == email.lower()))
        if user_id is None:
            raise NotFoundError
        await self._set_password(user_id, new)

    async def teams(self, user_id: uuid.UUID) -> list[tuple[Team, Role]]:
        async with self._sessions() as db:
            rows = await db.execute(
                select(Team, Membership.role)
                .join(Membership, Membership.team_id == Team.id)
                .where(Membership.user_id == user_id)
                .order_by(Team.name, Team.id)
            )
            return [(team, Role(role)) for team, role in rows]

    async def role(self, team_id: uuid.UUID, user_id: uuid.UUID) -> Role | None:
        async with self._sessions() as db:
            member = await db.get(Membership, (team_id, user_id))
            return Role(member.role) if member else None

    async def create_team(self, user_id: uuid.UUID, email: str, name: str) -> Team:
        async with self._sessions.begin() as db:
            return await _create_team(db, user_id, email, name)

    async def members(self, team_id: uuid.UUID) -> list[tuple[User, Role]]:
        async with self._sessions() as db:
            rows = await db.execute(
                select(User, Membership.role)
                .join(Membership, Membership.user_id == User.id)
                .where(Membership.team_id == team_id)
                .order_by(User.name, User.id)
            )
            return [(user, Role(role)) for user, role in rows]

    async def change_role(
        self, team_id: uuid.UUID, user_id: uuid.UUID, role: Role | None, *, by: str
    ) -> None:
        """Set a member's role, or remove them if it is None."""
        async with self._sessions.begin() as db:
            # Without this lock, two admins could demote each other at the same moment.
            await db.get(Team, team_id, with_for_update=True)
            member = await db.get(Membership, (team_id, user_id))
            if member is None:
                raise NotFoundError
            admins = await db.scalar(
                select(func.count()).where(
                    Membership.team_id == team_id, Membership.role == Role.ADMIN
                )
            )
            if member.role == Role.ADMIN and role != Role.ADMIN and admins == 1:
                raise ConflictError("A team needs at least one admin.")
            email = await db.scalar(select(User.email).where(User.id == user_id))
            if role is None:
                await db.delete(member)
                audit.record(db, team_id, by, "member.removed", email)
            else:
                audit.record(db, team_id, by, "member.role_changed", email, role=role)
                member.role = role

    async def invite(
        self, team_id: uuid.UUID, *, email: str, role: Role, by: str
    ) -> tuple[Invitation, str]:
        """Return an invitation and its secret, which can be shown only once."""
        token = secrets.token_urlsafe(32)
        async with self._sessions.begin() as db:
            invitation = Invitation(
                id=uuid.uuid7(),
                token_hash=hash_token(token),
                team_id=team_id,
                email=email.lower(),
                role=role,
                expires_at=await _now(db) + _INVITATION,
            )
            db.add(invitation)
            audit.record(db, team_id, by, "member.invited", invitation.email, role=role)
            return invitation, token

    async def invitations(self, team_id: uuid.UUID) -> list[Invitation]:
        async with self._sessions() as db:
            return list(
                await db.scalars(
                    select(Invitation)
                    .where(Invitation.team_id == team_id, Invitation.expires_at > func.now())
                    .order_by(Invitation.id)
                )
            )

    async def withdraw_invitation(
        self, team_id: uuid.UUID, invitation_id: uuid.UUID, *, by: str
    ) -> None:
        async with self._sessions.begin() as db:
            email = await db.scalar(
                delete(Invitation)
                .where(Invitation.id == invitation_id, Invitation.team_id == team_id)
                .returning(Invitation.email)
            )
            if email is None:
                raise NotFoundError
            audit.record(db, team_id, by, "member.invitation_withdrawn", email)

    async def look_up_invitation(self, token: str) -> tuple[Team, Invitation]:
        async with self._sessions() as db:
            invitation = await _find_invitation(db, token)
            return await db.get_one(Team, invitation.team_id), invitation

    async def accept_invitation(self, user_id: uuid.UUID, email: str, token: str) -> None:
        async with self._sessions.begin() as db:
            await _accept(db, user_id, email, token)

    async def _set_password(self, user_id: uuid.UUID, password: str) -> str:
        password_hash = await self._passwords.hash(password)
        async with self._sessions.begin() as db:
            user = await db.get_one(User, user_id, with_for_update=True)
            user.password_hash = password_hash
            await db.execute(delete(Session).where(Session.user_id == user_id))
            return _start_session(db, user_id)

    async def _count_attempt(self, key: str, limit: int) -> None:
        async with self._sessions.begin() as db:
            now = await _now(db)
            resets_at = now + _ATTEMPT_WINDOW
            expired = Attempts.resets_at <= now
            count = await db.scalar(
                insert(Attempts)
                .values(key=key, count=1, resets_at=resets_at)
                .on_conflict_do_update(
                    index_elements=["key"],
                    set_={
                        "count": case((expired, 1), else_=Attempts.count + 1),
                        "resets_at": case((expired, resets_at), else_=Attempts.resets_at),
                    },
                )
                .returning(Attempts.count)
            )
        if count is None or count > limit:
            raise SlowDownError("Too many attempts. Try again in 15 minutes.")


async def _create_team(db: AsyncSession, user_id: uuid.UUID, email: str, name: str) -> Team:
    team = Team(id=uuid.uuid7(), name=name)
    db.add(team)
    await db.flush()
    db.add(Membership(team_id=team.id, user_id=user_id, role=Role.ADMIN))
    audit.record(db, team.id, email, "team.created", name)
    await db.flush()
    return team


async def _find_invitation(db: AsyncSession, token: str) -> Invitation:
    invitation = await db.scalar(
        select(Invitation)
        .where(Invitation.token_hash == hash_token(token), Invitation.expires_at > func.now())
        .with_for_update()
    )
    if invitation is None:
        raise DeniedError("This invitation has expired or was already used.")
    return invitation


async def _accept(db: AsyncSession, user_id: uuid.UUID, email: str, token: str) -> None:
    invitation = await _find_invitation(db, token)
    if invitation.email != email:
        raise DeniedError("This invitation is for a different email address.")
    await db.execute(
        insert(Membership)
        .values(team_id=invitation.team_id, user_id=user_id, role=invitation.role)
        .on_conflict_do_nothing()
    )
    audit.record(db, invitation.team_id, email, "member.joined", email, role=invitation.role)
    await db.delete(invitation)


def _start_session(db: AsyncSession, user_id: uuid.UUID) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Session(token_hash=hash_token(token), user_id=user_id, expires_at=func.now() + SESSION))
    return token


async def _now(db: AsyncSession) -> datetime:
    now = await db.scalar(select(func.now()))
    assert isinstance(now, datetime)  # noqa: S101
    return now
