"""Shared database helpers: read settings from .env and open a connection.

The password is read from the environment and never printed. If a setting is
missing we stop with a message that names the variable but not any value.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REQUIRED_VARS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD")


class ConfigError(RuntimeError):
    """Raised when a required setting is missing or invalid."""


def read_db_settings(env: dict[str, str] | None = None) -> dict[str, str]:
    """Return the DB settings, or raise ConfigError naming what's missing.

    `env` lets tests pass a fake environment; normally we use os.environ
    after loading the project's .env file.
    """
    if env is None:
        load_dotenv(PROJECT_ROOT / ".env")
        env = dict(os.environ)

    missing = [name for name in REQUIRED_VARS if not env.get(name, "").strip()]
    if missing:
        raise ConfigError(
            "Missing database setting(s): "
            + ", ".join(missing)
            + ". Copy .env.example to .env and fill them in."
        )
    if not env["PGPORT"].isdigit():
        raise ConfigError("PGPORT must be a number (usually 5432).")
    return {name: env[name] for name in REQUIRED_VARS}


def get_engine() -> Engine:
    """Create a SQLAlchemy engine for the project database.

    URL.create keeps the password out of any string we might print:
    str(engine.url) shows it as '***'.
    """
    s = read_db_settings()
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=s["PGUSER"],
        password=s["PGPASSWORD"],
        host=s["PGHOST"],
        port=int(s["PGPORT"]),
        database=s["PGDATABASE"],
    )
    # connect_timeout: fail after 10 s instead of hanging if the server is down.
    return create_engine(url, connect_args={"connect_timeout": 10})
