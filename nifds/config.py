import os
from pathlib import Path
from typing import Literal

from psycopg.conninfo import make_conninfo
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    def __init__(self, **values):
        if "database_url" not in values and os.environ.get("CI_DATABASE_USER"):
            values["database_url"] = make_conninfo(
                host="database",
                dbname="cyberinvestors",
                user=os.environ["CI_DATABASE_USER"],
                password=os.environ["CI_DATABASE_PASSWORD"],
            )
        super().__init__(**values)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: SecretStr
    profile: Literal["offline"] = "offline"
    artifact_dir: Path = ROOT / "tests" / "fixtures"
