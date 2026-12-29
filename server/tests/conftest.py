import os

# Must be set before app modules read settings. Tests never touch the development database.
os.environ["WG_DATABASE_URL"] = "postgresql+asyncpg://weather:weather@localhost:55432/weather_test"
os.environ["WG_REDIS_URL"] = "redis://localhost:56379/9"
os.environ["WG_LLM_PROVIDER"] = "ollama"
os.environ["WG_PUSH_ENABLED"] = "false"
os.environ["LANGSMITH_TRACING"] = "false"

from pathlib import Path

import asyncpg
import httpx
import pytest
from sqlalchemy import text

from app.cache import get_cache
from app.db.models import Base
from app.db.session import engine, sessions
from app.main import app
from app.seed import seed
from app.services import conversations

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session", autouse=True)
async def database():
    c = await asyncpg.connect("postgresql://weather:weather@localhost:55432/weather")
    if not await c.fetchval("select 1 from pg_database where datname='weather_test'"):
        await c.execute("create database weather_test")
    await c.close()
    async with engine().begin() as db:
        await db.execute(text("create extension if not exists postgis"))
        await db.execute(text("create extension if not exists vector"))
        await db.run_sync(Base.metadata.drop_all)
        await db.run_sync(Base.metadata.create_all)
    await seed()
    await conversations.setup()
    yield
    await conversations.close()
    await engine().dispose()


@pytest.fixture(autouse=True)
async def clean(database):
    async with sessions()() as s:
        await s.execute(
            text(
                "truncate alerts, alert_districts, devices, device_places, notifications, feed_status, "
                "conversations cascade"
            )
        )
        await s.commit()
    await get_cache().r.flushdb()  # db 9, used only by tests


@pytest.fixture
async def db():
    async with sessions()() as s:
        yield s


@pytest.fixture
async def api():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as c:
        yield c
