"""Command line: stepwell migrate | serve | reset-password EMAIL."""

import argparse
import asyncio
import secrets

import uvicorn
from prometheus_client import start_http_server
from sqlalchemy.ext.asyncio import create_async_engine

from . import database
from .accounts.service import Accounts
from .api.app import create_app
from .config import Settings
from .logs import set_up_logs
from .metrics import registry


async def _reset_password(settings: Settings, email: str) -> None:
    db = create_async_engine(settings.database_url.get_secret_value())
    password = secrets.token_urlsafe(16)
    await Accounts(database.sessions(db)).reset_password(email, password)
    print(f"New password for {email}: {password}")
    await db.dispose()


async def _migrate(settings: Settings) -> None:
    db = create_async_engine(settings.database_url.get_secret_value())
    await database.migrate(db)
    await db.dispose()


def _serve(settings: Settings) -> None:
    set_up_logs()
    if settings.metrics_port:
        start_http_server(settings.metrics_port, settings.metrics_host, registry)
    db = create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=settings.database_pool,
        connect_args={"server_settings": {"statement_timeout": "30000"}},
    )
    app = create_app(
        db,
        public_url=settings.public_url.rstrip("/"),
        web=settings.web_dir,
        requests_per_second=settings.requests_per_second,
    )
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        forwarded_allow_ips=settings.trusted_proxies,
        log_config=None,
        access_log=False,  # the middleware writes a more useful line
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="stepwell")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database tables")
    commands.add_parser("serve", help="run the API")
    reset = commands.add_parser("reset-password", help="give a person a new password")
    reset.add_argument("email")
    args = parser.parse_args()
    settings = Settings()  # type: ignore[call-arg]  # read from the environment
    if args.command == "migrate":
        asyncio.run(_migrate(settings))
    elif args.command == "reset-password":
        asyncio.run(_reset_password(settings, args.email))
    else:
        _serve(settings)


if __name__ == "__main__":
    main()
