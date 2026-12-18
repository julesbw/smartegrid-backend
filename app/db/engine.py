from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


@dataclass(frozen=True)
class Database:
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]

    async def dispose(self) -> None:
        await self.engine.dispose()


def create_database(database_url: str) -> Database:
    """Build an async engine and short-lived session factory for one app."""

    url = make_url(database_url)
    if url.drivername not in {"sqlite+aiosqlite", "postgresql+asyncpg"}:
        raise ValueError(
            "DATABASE_URL must use sqlite+aiosqlite or postgresql+asyncpg"
        )

    if url.drivername == "sqlite+aiosqlite" and url.database not in {None, ":memory:"}:
        Path(url.database).expanduser().resolve().parent.mkdir(
            parents=True, exist_ok=True
        )

    engine = create_async_engine(
        url,
        pool_pre_ping=True,
        connect_args={"timeout": 30} if url.drivername == "sqlite+aiosqlite" else {},
    )

    if url.drivername == "sqlite+aiosqlite":

        @event.listens_for(engine.sync_engine, "connect")
        def enable_sqlite_integrity(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.close()

    return Database(
        engine=engine,
        sessions=async_sessionmaker(engine, expire_on_commit=False),
    )


async def require_migrated_schema(database: Database) -> None:
    """Fail early with an actionable message instead of creating tables."""

    try:
        async with database.engine.connect() as connection:
            result = await connection.execute(
                text("SELECT version_num FROM alembic_version")
            )
            if result.first() is None:
                raise RuntimeError(
                    "Database has no Alembic revision. Apply migrations with "
                    "`alembic upgrade head` before starting the API."
                )
    except SQLAlchemyError as error:
        raise RuntimeError(
            "Database schema is unavailable or not migrated. Configure a valid "
            "DATABASE_URL and run `alembic upgrade head` before starting the API."
        ) from error
