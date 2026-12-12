"""SQLAlchemy/SQLModel engine and session provider."""

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, event, text
from sqlmodel import Session, create_engine

from app.core.config import settings


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a database engine configured for SQLite or PostgreSQL."""
    url = database_url or settings.database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    db_engine = create_engine(url, echo=False, connect_args=connect_args)

    if url.startswith("sqlite"):

        @event.listens_for(db_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return db_engine


engine = create_db_engine()


def get_session() -> Generator[Session]:
    """Provide a transactional SQLModel session per request."""
    with Session(engine) as session:
        yield session


def check_database_health(db_engine: Engine | None = None) -> bool:
    """Execute a lightweight query to verify database connectivity."""
    target_engine = db_engine or engine
    with target_engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True
