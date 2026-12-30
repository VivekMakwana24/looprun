"""Strava sync: connections, webhook events and importing runs (docs/STRAVA.md).

A Strava run becomes an ordinary LoopRun run (same engine, same claim flow), with these differences:
- its id is derived from the Strava activity id, so a repeated event never makes a second run;
- it is private to its owner (Strava's API agreement: a user's Strava data is shown only to that user): no feed
  card for others, no shared route; the owner sees the whole route;
- it claims cells only when settings.strava_claims is on;
- a run the app already recorded for the same time is not imported again (no double credit).
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from pymongo.errors import DuplicateKeyError

from .resources import Resources
from .strava_client import StravaUnauthorized

log = logging.getLogger("looprun.strava")

RUN_TYPES = frozenset({"Run", "TrailRun"})  # VirtualRun (treadmill) has no route
RUN_NS = uuid.UUID("6b1f9d3e-2d55-4c8e-9a51-1a2c7f0e5b11")
DEFAULT_ACC_M = 5.0  # Strava gives no accuracy per point; its tracks are already cleaned by the recording device
OVERLAP_SHARE = 0.5  # a LoopRun run covering this much of the Strava activity's time counts as the same run
REFRESH_MARGIN_S = 300


def run_id_for(activity_id: int) -> str:
    return str(uuid.uuid5(RUN_NS, f"strava:{int(activity_id)}"))


def _now_s(res: Resources) -> int:
    return res.clock() // 1000


def _parse_start(raw: str) -> int:
    """'2026-12-30T06:01:02Z' -> epoch ms."""
    return int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() * 1000)


def _athlete_name(athlete: dict | None) -> str:
    if not athlete:
        return ""
    first, last = (athlete.get("firstname") or "").strip(), (athlete.get("lastname") or "").strip()
    return (f"{first} {last[:1]}." if last else first)[:40]


# ------------------------------------------------------------------ connection
async def save_connection(res: Resources, user_id: str, token: dict, scope: str) -> dict:
    """Store the tokens from Strava's code exchange. One Strava athlete belongs to one LoopRun account."""
    athlete = token.get("athlete") or {}
    athlete_id = int(athlete["id"])
    taken = await res.db.strava_connections.find_one({"athlete_id": athlete_id, "_id": {"$ne": user_id}}, {"_id": 1})
    if taken is not None:
        raise ValueError("athlete_taken")
    doc = {
        "athlete_id": athlete_id,
        "athlete_name": _athlete_name(athlete),
        "access_token": token["access_token"],
        "refresh_token": token["refresh_token"],
        "expires_at": int(token["expires_at"]),
        "scope": scope,
        "connected_at": res.clock(),
        "status": "ok",
    }
    await res.db.strava_connections.update_one(
        {"_id": user_id}, {"$set": doc, "$setOnInsert": {"imported": 0}}, upsert=True
    )
    return {"_id": user_id, **doc}


async def fresh_token(res: Resources, client: Any, conn: dict) -> str:
    """A valid access token, refreshed (and stored) when it is about to expire."""
    if conn["expires_at"] - REFRESH_MARGIN_S > _now_s(res):
        return conn["access_token"]
    try:
        tok = await client.refresh(conn["refresh_token"])
    except StravaUnauthorized:
        await res.db.strava_connections.update_one({"_id": conn["_id"]}, {"$set": {"status": "reconnect"}})
        raise
    sets = {
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token") or conn["refresh_token"],
        "expires_at": int(tok["expires_at"]),
        "status": "ok",
    }
    await res.db.strava_connections.update_one({"_id": conn["_id"]}, {"$set": sets})
    conn.update(sets)
    return conn["access_token"]


async def disconnect(res: Resources, client: Any, user_id: str, revoke: bool) -> int:
    """End the connection and delete what came from Strava (runs, routes). Cells already won stay with their decay.
    Returns how many imported runs were removed."""
    conn = await res.db.strava_connections.find_one({"_id": user_id})
    if conn is not None and revoke:
        await client.deauthorize(conn["access_token"])
    await res.db.strava_connections.delete_one({"_id": user_id})
    return await delete_imported_runs(res, user_id)


async def delete_imported_runs(res: Resources, user_id: str) -> int:
    ids = [r["_id"] async for r in res.db.runs.find({"user_id": user_id, "source": "strava"}, {"_id": 1})]
    for rid in ids:
        await _delete_run(res, rid)
    await res.db.strava_activities.delete_many({"user_id": user_id})
    return len(ids)


async def _delete_run(res: Resources, run_id: str) -> None:
    db = res.db
    await db.run_fixes.delete_one({"_id": run_id})
    await db.kudos.delete_many({"run_id": run_id})
    await db.comments.delete_many({"run_id": run_id})
    await db.runs.delete_one({"_id": run_id, "source": "strava"})


# ------------------------------------------------------------------ events
async def handle_event(res: Resources, client: Any, ev: dict) -> str:
    """One webhook event. Returns what was done (for logs and tests)."""
    owner = int(ev["owner_id"])
    conn = await res.db.strava_connections.find_one({"athlete_id": owner})
    if conn is None:
        return "unknown_athlete"
    updates = ev.get("updates") or {}
    if ev["object_type"] == "athlete":
        if str(updates.get("authorized", "")).lower() == "false":
            n = await disconnect(res, client, conn["_id"], revoke=False)
            log.info("strava_deauthorized", extra={"runs_removed": n})
            return "deauthorized"
        return "ignored"
    activity_id = int(ev["object_id"])
    aspect = ev["aspect_type"]
    if aspect == "delete":
        return await remove_activity(res, conn["_id"], activity_id)
    if aspect == "update" and await res.db.strava_activities.find_one({"_id": activity_id}) is not None:
        if "type" in updates and str(updates["type"]) not in RUN_TYPES:
            return await remove_activity(res, conn["_id"], activity_id)
        if "title" in updates:
            await res.db.runs.update_one(
                {"_id": run_id_for(activity_id), "user_id": conn["_id"]},
                {"$set": {"title": _title(str(updates["title"]))}},
            )
            return "renamed"
        return "ignored"
    if aspect == "update" and not ({"type", "private"} & set(updates)):
        return "ignored"  # a new title on something that is not an imported run
    return await import_activity(res, client, conn, activity_id)  # create, or an update that may make it a run


async def remove_activity(res: Resources, user_id: str, activity_id: int) -> str:
    m = await res.db.strava_activities.find_one({"_id": activity_id, "user_id": user_id})
    await res.db.strava_activities.delete_one({"_id": activity_id, "user_id": user_id})
    if m is None or m.get("status") != "imported":
        return "not_imported"
    await _delete_run(res, m["run_id"])
    await res.db.strava_connections.update_one({"_id": user_id}, {"$inc": {"imported": -1}})
    return "removed"


def _title(raw: str) -> str:
    text = " ".join(raw.split())
    return "".join(ch for ch in text if ch.isprintable())[:60]


async def _overlapping_run(res: Resources, user_id: str, start: int, end: int) -> dict | None:
    """A run the app recorded for (most of) the same time: the same run, already counted."""
    q = {"user_id": user_id, "source": {"$ne": "strava"}, "started_at": {"$lt": end}, "ended_at": {"$gt": start}}
    span = max(1, end - start)
    async for r in res.db.runs.find(q, {"started_at": 1, "ended_at": 1}):
        shared = min(end, r["ended_at"]) - max(start, r["started_at"])
        shorter = max(1, min(span, r["ended_at"] - r["started_at"]))
        if shared / shorter >= OVERLAP_SHARE:
            return r
    return None


def _fixes(start_ms: int, latlng: list, times: list, max_fixes: int) -> list[list]:
    pts = []
    for i, p in enumerate(latlng):
        if not (isinstance(p, list | tuple) and len(p) == 2):
            continue
        t = times[i] if i < len(times) else None
        if t is None:
            continue
        lat, lng = float(p[0]), float(p[1])
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            pts.append([lat, lng, start_ms + int(float(t) * 1000), DEFAULT_ACC_M, False])
    pts.sort(key=lambda f: f[2])
    if len(pts) > max_fixes:  # keep the first and last point, thin evenly
        step = len(pts) / (max_fixes - 1)
        pts = [pts[int(i * step)] for i in range(max_fixes - 1)] + [pts[-1]]
    return pts


async def import_activity(res: Resources, client: Any, conn: dict, activity_id: int, enqueue: Any = None) -> str:
    """Fetch one Strava activity and turn it into a LoopRun run. Idempotent per activity."""
    db, user_id = res.db, conn["_id"]
    rid = run_id_for(activity_id)
    if await db.runs.find_one({"_id": rid}, {"_id": 1}) is not None:
        return "already_imported"
    user = await db.users.find_one({"_id": user_id}, {"deleting": 1})
    if user is None or user.get("deleting"):
        return "no_user"
    token = await fresh_token(res, client, conn)
    act = await client.get_activity(token, activity_id)
    if act is None:
        return "not_found"
    if int((act.get("athlete") or {}).get("id", conn["athlete_id"])) != conn["athlete_id"]:
        return "not_owner"
    sport = act.get("sport_type") or act.get("type")
    if sport not in RUN_TYPES:
        return "not_a_run"
    if act.get("manual") or act.get("trainer"):
        return "no_gps"
    start = _parse_start(act["start_date"])
    end = start + int(act.get("elapsed_time") or 0) * 1000
    dup = await _overlapping_run(res, user_id, start, end)
    if dup is not None:
        await db.strava_activities.update_one(
            {"_id": activity_id},
            {"$set": {"user_id": user_id, "status": "duplicate", "run_id": dup["_id"], "at": res.clock()}},
            upsert=True,
        )
        return "duplicate"
    streams = await client.get_streams(token, activity_id)
    fixes = _fixes(start, streams.get("latlng") or [], streams.get("time") or [], res.settings.max_fixes)
    if len(fixes) < 2:
        return "no_gps"
    doc: dict[str, Any] = {
        "_id": rid,
        "user_id": user_id,
        "source": "strava",
        "strava_activity_id": activity_id,
        "started_at": fixes[0][2],
        "ended_at": max(fixes[-1][2], end),
        "received_at": res.clock(),
        "integrity_token": None,
        "integrity_verdict": "strava",
        "fix_count": len(fixes),
        "status": "processing",
        "cells_claimed": 0,
        "cells_taken_from_others": 0,
        "flags": [],
        "loops": [],
        "title": _title(act.get("name") or "") or None,
        "visibility": "private",  # Strava data is shown to its owner only
        "route_shared": False,
        "no_claims": not res.settings.strava_claims,
    }
    try:
        await db.runs.insert_one(doc)
    except DuplicateKeyError:
        return "already_imported"
    from .processing import expiry  # noqa: PLC0415

    try:
        await db.run_fixes.insert_one(
            {
                "_id": rid,
                "user_id": user_id,
                "fixes": fixes,
                "expire_at": expiry(res, res.settings.fixes_retention_days),
            }
        )
    except DuplicateKeyError:
        pass
    await db.strava_activities.update_one(
        {"_id": activity_id},
        {"$set": {"user_id": user_id, "status": "imported", "run_id": rid, "at": res.clock()}},
        upsert=True,
    )
    await db.strava_connections.update_one(
        {"_id": user_id}, {"$inc": {"imported": 1}, "$set": {"last_import_at": res.clock()}}
    )
    if enqueue is None:
        from .worker import enqueue_run as enqueue  # noqa: PLC0415
    enqueue(rid)
    log.info("strava_imported", extra={"run_id": rid, "fixes": len(fixes)})
    return "imported"


async def backfill(res: Resources, client: Any, user_id: str) -> int:
    """Import the runs of the last settings.strava_backfill_days days (at most strava_backfill_max)."""
    s = res.settings
    conn = await res.db.strava_connections.find_one({"_id": user_id})
    if conn is None or s.strava_backfill_days == 0 or s.strava_backfill_max == 0:
        return 0
    token = await fresh_token(res, client, conn)
    after = _now_s(res) - s.strava_backfill_days * 86_400
    acts = await client.list_activities(token, after, s.strava_backfill_max)
    n = 0
    for a in acts[: s.strava_backfill_max]:
        if (a.get("sport_type") or a.get("type")) not in RUN_TYPES:
            continue
        if await import_activity(res, client, conn, int(a["id"])) == "imported":
            n += 1
    return n


async def status_of(res: Resources, user_id: str) -> dict:
    conn = await res.db.strava_connections.find_one({"_id": user_id})
    out: dict[str, Any] = {"available": res.settings.strava_enabled, "connected": conn is not None}
    if conn is not None:
        out.update(
            athlete_name=conn.get("athlete_name") or None,
            connected_at=conn.get("connected_at"),
            last_import_at=conn.get("last_import_at"),
            imported_runs=max(0, int(conn.get("imported", 0))),
            needs_reconnect=conn.get("status") == "reconnect",
            claims_territory=res.settings.strava_claims,
        )
    return out
