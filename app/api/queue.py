import json
from typing import Any

from redis.asyncio import Redis

from app.api.config import settings


def get_redis(url: str | None = None) -> Redis:
    return Redis.from_url(url or settings.redis_url, decode_responses=True)


async def enqueue_link_check(redis: Redis, code: str) -> None:
    payload = json.dumps({"code": code})
    await redis.rpush(settings.redis_queue_key, payload)


async def dequeue_link_check(redis: Redis, timeout_seconds: int | None = None) -> dict[str, Any] | None:
    timeout = settings.worker_poll_timeout_seconds if timeout_seconds is None else timeout_seconds
    item = await redis.blpop(settings.redis_queue_key, timeout=timeout)
    if not item:
        return None
    _, payload = item
    return json.loads(payload)
