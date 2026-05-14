"""Command line: stepwell migrate | serve | create-team NAME."""

import argparse
import asyncio
import uuid

import uvicorn
from sqlalchemy.ext.asyncio import create_async_engine

from . import database
from .accounts import keys
from .api.app import create_app
from .config import Settings
from .engine.models import KeyScope, Team


async def _create_team(settings: Settings, name: str) -> None:
    db = create_async_engine(settings.database_url.get_secret_value())
    sessions = database.sessions(db)
    team = uuid.uuid7()
    async with sessions.begin() as s:
        s.add(Team(id=team, name=name))
    for scope in KeyScope:
        _, key = await keys.create_key(
            sessions, team, f"first {scope} key", scope, by="command line"
        )
        print(f"{scope}: {key}")
    await db.dispose()


async def _migrate(settings: Settings) -> None:
    db = create_async_engine(settings.database_url.get_secret_value())
    await database.migrate(db)
    await db.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="stepwell")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database tables")
    commands.add_parser("serve", help="run the API")
    commands.add_parser("create-team", help="add a team and print its keys").add_argument("name")
    args = parser.parse_args()
    settings = Settings()  # type: ignore[call-arg]  # read from the environment
    if args.command == "migrate":
        asyncio.run(_migrate(settings))
    elif args.command == "create-team":
        asyncio.run(_create_team(settings, args.name))
    else:
        db = create_async_engine(settings.database_url.get_secret_value(), pool_pre_ping=True)
        uvicorn.run(create_app(db), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
