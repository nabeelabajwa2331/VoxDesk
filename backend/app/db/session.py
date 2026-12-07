"""Database engine and sessions, configured from DATABASE_URL (shell env or backend/.env)."""

import os
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[2]

# Variables already set in the shell win over backend/.env.
load_dotenv(BACKEND_DIR / ".env", override=False)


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
    return create_engine(get_database_url(), pool_pre_ping=True)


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
