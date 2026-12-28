from __future__ import annotations

from threading import Lock

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from . import config

_engines: dict[str, object] = {}
_engines_lock = Lock()


def get_engine(db_path=None):
    path = str(db_path or config.db_path())
    with _engines_lock:
        engine = _engines.get(path)
        if engine is None:
            url = "sqlite:///" + path.replace("\\", "/")
            engine = create_engine(
                url,
                connect_args={"check_same_thread": False, "timeout": 30},
                future=True,
            )

            @event.listens_for(engine, "connect")
            def _on_connect(dbapi_connection, _record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

            _engines[path] = engine
        return engine


def get_sessionmaker(db_path=None):
    return sessionmaker(
        bind=get_engine(db_path),
        autoflush=False,
        expire_on_commit=False,
        future=True,
    )


def get_db():
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


def reset_engine_cache() -> None:
    with _engines_lock:
        for engine in _engines.values():
            engine.dispose()
        _engines.clear()
