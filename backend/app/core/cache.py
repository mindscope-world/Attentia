"""Thin Redis JSON cache used for read-heavy endpoints (campaign feed, analytics)."""

import json
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

_client: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _client
    if _client is None:
        _client = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _client


async def cached(key: str, loader: Callable[[], Awaitable[Any]], ttl: int | None = None) -> Any:
    """Return the cached JSON value for `key`, or compute, store and return it.

    Cache failures never break the request: on any cache error we fall back to the loader.
    Catches Exception (not just RedisError) because a misconfigured Redis URL
    (e.g. an Upstash REST endpoint instead of redis://) can raise non-RedisError
    exceptions that would otherwise 500 the endpoint.
    """
    try:
        r = get_redis()
    except Exception:
        return await loader()
    try:
        hit = await r.get(key)
        if hit is not None:
            return json.loads(hit)
    except Exception:
        return await loader()
    value = await loader()
    try:
        await r.set(key, json.dumps(value, default=str), ex=ttl or settings.cache_ttl_seconds)
    except Exception:
        pass
    return value


async def invalidate(*patterns: str) -> None:
    try:
        r = get_redis()
    except Exception:
        return
    try:
        for pattern in patterns:
            async for key in r.scan_iter(match=pattern):
                await r.delete(key)
    except Exception:
        pass


async def ping() -> bool:
    try:
        return bool(await get_redis().ping())
    except Exception:
        return False
