from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings
from .database_url import asyncpg_database_url

settings = get_settings()

engine = create_async_engine(
    asyncpg_database_url(settings.database_url.get_secret_value()),
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout_seconds,
    pool_recycle=settings.db_pool_recycle_seconds,
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={
        "server_settings": {"statement_timeout": "15000"},
        "timeout": 10,
        "command_timeout": 15,
    },
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
