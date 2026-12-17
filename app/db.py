"""Database engine, session factory and table setup (SQLAlchemy 2.0, SQLite by default)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

log = logging.getLogger("merch.db")


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """Current time as naive UTC. SQLite stores naive datetimes as they are."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        if url in ("sqlite://", "sqlite:///:memory:"):
            # One shared in-memory database for the whole process (tests).
            return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url)


def make_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create any missing tables and columns. Existing data is left alone."""
    from app import models  # noqa: F401  (importing registers the tables)

    Base.metadata.create_all(engine)
    _add_missing_columns(engine)


def _add_missing_columns(engine: Engine) -> None:
    """create_all does not change a table that already exists. Add each column the models have and the
    table lacks. A nullable column is added in place, so no row is touched. A required column cannot be
    added without a value for old rows, so it is logged and left for a reset (seed.py --reset)."""
    with engine.begin() as conn:
        inspector = inspect(conn)
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            present = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present:
                    continue
                if not column.nullable:
                    log.warning("table %s lacks required column %s; reset the database to add it", table.name, column.name)
                    continue
                column_type = column.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {column_type}'))
                log.info("added column %s.%s", table.name, column.name)


def reset_db(engine: Engine) -> None:
    """Drop every table and create them again. Used by seed.py --reset."""
    from app import models  # noqa: F401

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
