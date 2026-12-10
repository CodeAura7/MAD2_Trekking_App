import json
import redis
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager

db = SQLAlchemy()
jwt = JWTManager()

_redis_client = None


def get_redis_client(redis_url="redis://localhost:6379/0"):
    """Return a shared Redis client, or None if Redis is unreachable."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
    return _redis_client


def cache_get(redis_url, key):
    """Safely read JSON-serialized value from Redis cache."""
    try:
        client = get_redis_client(redis_url)
        raw = client.get(key)
        return json.loads(raw) if raw is not None else None
    except Exception:
        return None


def cache_set(redis_url, key, value, ttl_seconds=60):
    """Safely write JSON-serialized value to Redis cache with expiry."""
    try:
        client = get_redis_client(redis_url)
        client.setex(key, ttl_seconds, json.dumps(value))
    except Exception:
        pass


def cache_invalidate_prefix(redis_url, prefix):
    """Invalidate cached keys matching prefix when treks or bookings change."""
    try:
        client = get_redis_client(redis_url)
        keys = list(client.scan_iter(match=f"{prefix}*"))
        if keys:
            client.delete(*keys)
    except Exception:
        pass
