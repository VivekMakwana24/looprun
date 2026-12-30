"""Connections (Mongo, Redis) and the clock, bundled so tests can swap them for fakes."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from .config import Settings


def system_clock() -> int:
    """Epoch milliseconds."""
    return int(time.time() * 1000)


@dataclass
class Resources:
    settings: Settings
    db: Any  # motor / mongomock-motor database
    redis: Any  # redis.asyncio.Redis / fakeredis.aioredis.FakeRedis
    clock: Callable[[], int] = system_clock
    closers: list[Callable[[], Awaitable[None]]] = field(default_factory=list)

    async def close(self) -> None:
        for c in self.closers:
            try:
                await c()
            except Exception:  # noqa: BLE001 - closing must never raise
                pass


def build_resources(settings: Settings) -> Resources:
    from motor.motor_asyncio import AsyncIOMotorClient  # noqa: PLC0415
    from redis.asyncio import from_url  # noqa: PLC0415

    mongo = AsyncIOMotorClient(settings.mongo_url, tz_aware=True)
    try:
        db = mongo.get_default_database()
    except Exception:  # noqa: BLE001 - URL without a database name
        db = mongo[settings.mongo_db]
    redis = from_url(settings.redis_url, decode_responses=True)

    async def close_redis() -> None:
        await redis.aclose()

    async def close_mongo() -> None:
        mongo.close()

    return Resources(settings=settings, db=db, redis=redis, closers=[close_redis, close_mongo])


# Tests install a factory returning fakes; production uses build_resources.
_factory: Callable[[Settings], Resources] | None = None


def set_resource_factory(factory: Callable[[Settings], Resources] | None) -> None:
    global _factory
    _factory = factory


def make_resources(settings: Settings) -> Resources:
    return (_factory or build_resources)(settings)


async def ensure_indexes(db: Any) -> None:
    await db.users.create_index("google_sub", unique=True)
    await db.runs.create_index("user_id")
    await db.run_fixes.create_index("user_id")
    # Raw GPS: documents with an `expire_at` date are deleted by Mongo's TTL monitor at that time.
    await db.run_fixes.create_index("expire_at", expireAfterSeconds=0)
    await db.run_claims.create_index("user_id")
    await db.run_claims.create_index("refs")
    await db.run_claims.create_index("expire_at", expireAfterSeconds=0)
    await db.runs.create_index([("status", 1), ("received_at", 1)])
    await db.cell_power.create_index([("cell", 1), ("user_id", 1)], unique=True)
    await db.cell_power.create_index("user_id")
    await db.cells.create_index([("lat", 1), ("lng", 1)])
    await db.cells.create_index("owner_id")
    await db.cells.create_index("public_owner_id")
    await db.cells.create_index("pending_owner_id")
    await db.reports.create_index("expire_at", expireAfterSeconds=0)
    await db.reports.create_index("reporter_id")
    # --- Phase 1a (docs/PHASE1_SPEC.md 0.6) ---
    await db.runs.create_index([("user_id", 1), ("status", 1), ("processed_at", -1), ("_id", -1)])
    await db.runs.create_index([("user_id", 1), ("started_at", -1), ("_id", -1)])
    await db.battle_events.create_index([("victim_id", 1), ("at", -1)])
    await db.battle_events.create_index([("taker_id", 1), ("at", -1)])
    await db.battle_events.create_index("run_id")
    await db.battle_events.create_index("expire_at", expireAfterSeconds=0)
    await db.users.create_index("name_lower")
    await db.follows.create_index([("follower_id", 1), ("followee_id", 1)], unique=True)
    await db.follows.create_index([("followee_id", 1), ("at", -1), ("_id", -1)])
    await db.follows.create_index([("follower_id", 1), ("at", -1), ("_id", -1)])
    await db.notifications.create_index([("user_id", 1), ("visible_at", -1), ("_id", -1)])
    await db.notifications.create_index([("user_id", 1), ("read", 1), ("visible_at", 1)])
    await db.notifications.create_index("actor_id")
    await db.notifications.create_index("expire_at", expireAfterSeconds=0)
    await db.kudos.create_index("run_id")
    await db.kudos.create_index("user_id")
    await db.kudos.create_index("run_owner_id")
    await db.comments.create_index([("run_id", 1), ("created_at", 1), ("_id", 1)])
    await db.comments.create_index("author_id")
    await db.comments.create_index("run_owner_id")
    await db.blocks.create_index([("blocker_id", 1), ("blocked_id", 1)], unique=True)
    await db.blocks.create_index("blocked_id")
    await db.reports.create_index([("state", 1), ("created_at", 1)])
    # one report per reporter and target for the kinds of phase 1a (the old kinds `run` and `cell` stay repeatable)
    await db.reports.create_index(
        [("reporter_id", 1), ("kind", 1), ("target_id", 1)],
        unique=True,
        partialFilterExpression={"kind": {"$in": ["user", "comment", "run_card"]}},
    )
    await db.moderation_log.create_index("expire_at", expireAfterSeconds=0)
    # Strava sync: one Strava athlete per account; imported activities by Strava id (docs/STRAVA.md)
    await db.strava_connections.create_index("athlete_id", unique=True)
    await db.strava_activities.create_index("user_id")
    await db.runs.create_index([("user_id", 1), ("started_at", 1)])
