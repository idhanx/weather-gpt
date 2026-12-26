import json
import logging
from functools import lru_cache
from typing import Any

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.config import get_settings

log = logging.getLogger(__name__)


class Cache:
    """Redis wrapper. A Redis outage degrades to cache misses rather than failing requests."""

    def __init__(self, url: str):
        self.r = redis.from_url(url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2)

    async def get(self, key: str) -> Any | None:
        try:
            v = await self.r.get(key)
        except (RedisError, OSError) as e:
            log.warning("cache get failed: %s", e)
            return None
        return json.loads(v) if v else None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        try:
            await self.r.set(key, json.dumps(value), ex=ttl)
        except (RedisError, OSError) as e:
            log.warning("cache set failed: %s", e)

    async def hit(self, key: str, window_s: int) -> int | None:
        """Count a hit in a fixed window. None means Redis is unavailable."""
        try:
            async with self.r.pipeline(transaction=True) as p:
                p.incr(key)
                p.expire(key, window_s, nx=True)
                return (await p.execute())[0]
        except (RedisError, OSError) as e:
            log.warning("rate counter failed: %s", e)
            return None


@lru_cache
def get_cache() -> Cache:
    return Cache(get_settings().redis_url)
