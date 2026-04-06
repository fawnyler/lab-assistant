from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session, DeclarativeBase
from app.config import settings

# === ASYNC (для FastAPI роутеров) ===
_async_connect_args = {}
if settings.is_sqlite:
    _async_connect_args = {"check_same_thread": False}

async_engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    connect_args=_async_connect_args,
)
AsyncSessionLocal = async_sessionmaker(
    async_engine, class_=AsyncSession, expire_on_commit=False
)


async def get_async_db():
    async with AsyncSessionLocal() as session:
        yield session


# === SYNC (для Celery/background threads) ===
_sync_connect_args = {}
if settings.is_sqlite:
    _sync_connect_args = {"check_same_thread": False}

sync_engine = create_engine(
    settings.sync_database_url,
    echo=settings.DEBUG,
    connect_args=_sync_connect_args,
)
SyncSessionLocal = sessionmaker(
    sync_engine, class_=Session, expire_on_commit=False
)


def get_sync_db():
    db = SyncSessionLocal()
    try:
        yield db
    finally:
        db.close()


class Base(DeclarativeBase):
    pass


# === WAL mode для SQLite (улучшает параллельный доступ) ===
if settings.is_sqlite:
    @event.listens_for(sync_engine, "connect")
    def set_sqlite_wal_sync(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.close()

    @event.listens_for(async_engine.sync_engine, "connect")
    def set_sqlite_wal_async(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.close()
