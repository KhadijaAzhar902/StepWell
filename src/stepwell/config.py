"""Settings read from STEPWELL_* environment variables."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STEPWELL_")

    database_url: SecretStr
    host: str = "127.0.0.1"
    port: int = 8000
    # Where people open Stepwell. Without https, sign-in cookies are not protected in transit.
    public_url: str = "http://localhost:8000"
    # The built web app. Without it, only the API is served.
    web_dir: Path | None = None
