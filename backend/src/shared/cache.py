"""Thin Redis cache helpers.

Central place for cache key names and JSON (de)serialization so the read
paths and the invalidation sites cannot drift.

No policy here: TTLs and "when to invalidate" live with the callers.
"""

import json
from typing import Any

from src.shared.redis_client import redis_client


# ---------------------------------------------------------------------------
# Key builders
# ---------------------------------------------------------------------------

def categories_all_key() -> str:
    return "catalog:categories:all"


def departments_all_key() -> str:
    return "catalog:departments:all"


def user_key(user_id: int) -> str:
    return f"auth:user:{user_id}"


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------

async def get_json(key: str) -> Any | None:
    """Return the JSON-decoded value for `key`, or None on miss."""
    raw = await redis_client.get(key)
    if raw is None:
        return None
    return json.loads(raw)


async def set_json(key: str, value: Any, ttl_seconds: int) -> None:
    """Serialize `value` to JSON and store it under `key` with a TTL."""
    await redis_client.set(key, json.dumps(value), ex=ttl_seconds)


async def delete(key: str) -> None:
    """Invalidate a single key. No-op if the key does not exist."""
    await redis_client.delete(key)