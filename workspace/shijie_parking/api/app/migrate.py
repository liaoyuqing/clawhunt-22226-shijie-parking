from __future__ import annotations

from sqlalchemy import text

from . import config
from .db import get_engine
from .timeutil import now_iso


def run_migrations() -> list[str]:
    engine = get_engine()
    migrations_dir = config.API_DIR / "migrations"
    applied_now: list[str] = []
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
        )
        applied = {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))}
        for path in sorted(migrations_dir.glob("*.sql")):
            if path.name in applied:
                continue
            sql = path.read_text(encoding="utf-8")
            statements = [part.strip() for part in sql.split(";") if part.strip()]
            for statement in statements:
                conn.execute(text(statement))
            conn.execute(
                text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, :t)"),
                {"v": path.name, "t": now_iso()},
            )
            applied_now.append(path.name)
    return applied_now
