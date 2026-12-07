"""Database engine and sessions, configured from DATABASE_URL (shell env or backend/.env)."""

import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

import app.core.config  # noqa: F401  loads backend/.env (shell variables win)


def get_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "Set DATABASE_URL (in backend/.env or the shell), e.g. "
            "postgresql+psycopg://postgres:postgres@localhost:5432/voxdesk"
        )
    return url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Created on first use, so importing models never needs a database."""
    # connect_timeout: fail fast (and let /api/health answer 503) when PostgreSQL is down,
    # instead of blocking a worker on the OS-level TCP retry.
    timeout = int(os.environ.get("DATABASE_CONNECT_TIMEOUT", "5"))
    return create_engine(get_database_url(), pool_pre_ping=True, connect_args={"connect_timeout": timeout})


@lru_cache(maxsize=1)
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False)


def new_session() -> Session:
    return _session_factory()()


def get_db() -> Iterator[Session]:
    """One session per request; use as a FastAPI dependency: `db: Session = Depends(get_db)`."""
    with new_session() as session:
        yield session


def check_connection() -> str:
    """Run a trivial query and return the PostgreSQL server version."""
    with get_engine().connect() as conn:
        conn.execute(text("select 1"))
        return conn.execute(text("select version()")).scalar_one()
