from __future__ import annotations

from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from admin_framework.core.config import BACKEND_DIR, get_settings


def _build_engine() -> Engine:
    settings = get_settings()
    url = make_url(settings.database.url)
    backend = url.get_backend_name()

    kwargs: dict = {
        "echo": settings.database.echo,
        "pool_pre_ping": backend != "sqlite",
    }

    if backend == "sqlite":
        database = url.database
        if database and database != ":memory:":
            db_path = Path(database)
            if not db_path.is_absolute():
                db_path = (BACKEND_DIR / db_path).resolve()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            url = url.set(database=str(db_path))
        kwargs["connect_args"] = {"check_same_thread": False}
        if not database or database == ":memory:":
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_size"] = settings.database.pool_size
        kwargs["pool_recycle"] = settings.database.pool_recycle

    engine = create_engine(url, **kwargs)

    if backend == "sqlite":
        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _record):  # pragma: no cover
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
