from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.api.config import settings


class Base(DeclarativeBase):
    pass


def _connect_args(url: str) -> dict:
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


def make_engine(database_url: str | None = None):
    url = database_url or settings.database_url
    return create_async_engine(url, future=True, echo=False, connect_args=_connect_args(url))


def make_session_factory(bind_engine):
    return async_sessionmaker(bind_engine, expire_on_commit=False, class_=AsyncSession)


engine = make_engine()
SessionLocal = make_session_factory(engine)


def configure_db(database_url: str) -> None:
    """Reconfigure global engine/session (used by tests)."""
    global engine, SessionLocal
    engine = make_engine(database_url)
    SessionLocal = make_session_factory(engine)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


async def init_db(bind_engine=None) -> None:
    eng = bind_engine or engine
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
