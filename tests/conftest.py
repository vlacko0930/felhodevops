import os

# Set test env before importing app modules that read settings
os.environ["APP_ENV"] = "test"
os.environ["APP_LOG_LEVEL"] = "WARNING"
os.environ["APP_BASE_URL"] = "http://testserver"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_linkpulse.db"
os.environ["REDIS_URL"] = "redis://localhost:6379/0"
os.environ["REDIS_QUEUE_KEY"] = "linkpulse:test:queue"

import fakeredis.aioredis
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api import db as dbmod
from app.api.main import create_app


@pytest_asyncio.fixture
async def test_engine(tmp_path):
    db_path = tmp_path / "test.db"
    url = f"sqlite+aiosqlite:///{db_path}"
    dbmod.configure_db(url)
    await dbmod.init_db()
    yield dbmod.engine
    await dbmod.engine.dispose()


@pytest_asyncio.fixture
async def redis_client():
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    try:
        yield client
    finally:
        await client.aclose()


@pytest_asyncio.fixture
async def app(test_engine, redis_client):
    application = create_app()
    application.state.redis = redis_client

    async def override_get_db():
        async with dbmod.SessionLocal() as session:
            yield session

    application.dependency_overrides[dbmod.get_db] = override_get_db
    yield application
    application.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c
