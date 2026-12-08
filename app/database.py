"""Database engine, session factory and the FastAPI DB dependency."""

from collections.abc import Iterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def _ensure_sqlite_dir(url: str) -> None:
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)


def init_db(database_url: str) -> tuple[Engine, sessionmaker[Session]]:
    """Create the engine, create missing tables and return (engine, session factory)."""
    _ensure_sqlite_dir(database_url)
    is_sqlite = database_url.startswith("sqlite")
    if is_sqlite:
        engine = create_engine(database_url, connect_args={"check_same_thread": False})
    else:
        # Neon suspends idle databases and drops their connections: test each pooled
        # connection before use and recycle them well before the idle timeout.
        engine = create_engine(database_url, pool_pre_ping=True, pool_recycle=300, pool_size=5)

    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    from app import models  # noqa: F401  (registers the tables on Base.metadata)

    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, session_factory


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()
