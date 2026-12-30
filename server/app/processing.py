"""Run processing (engine -> cells, cell power, ownership) and account deletion.

Everything that changes ownership runs under locks (locks.LockSet: one per user, one per H3 res-5 region).
Processing is idempotent: the claim for a run is first *planned* and stored in `run_claims`
(absolute new values per cell), then applied with guarded absolute writes, so a redelivered task can never
add credit twice.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pymongo.errors import DuplicateKeyError

from . import engine_adapter as eng
from . import runview
from .cellview import _users_in_neighbourhoods, change_fields
from .errors import RETRYABLE, LockTimeout
from .events import publish_changes, publish_user_deleted
from .freeze import settle_expired
from .locks import REGION_RES, LockSet, region_key, user_key
from .notifications import notify_cells_taken
from .resources import Resources

log = logging.getLogger("looprun.processing")

DAY_MS = 86_400_000


def expiry(res: Resources, days: int) -> datetime:
    return datetime.fromtimestamp(res.clock() / 1000, UTC) + timedelta(days=days)


async def active_freezes(db: Any, user_ids: set[str], now: int) -> dict[str, int]:
    out: dict[str, int] = {}
    if not user_ids:
        return out
    async for u in db.users.find({"_id": {"$in": sorted(user_ids)}}, {"freeze_until": 1}):
        fu = u.get("freeze_until")
        if fu and fu > now:
            out[u["_id"]] = fu
    return out


# ------------------------------------------------------------------ run processing
async def process_run_by_id(res: Resources, run_id: str, final: bool = True) -> None:
    """Process one run. Infrastructure errors (RETRYABLE) are re-raised so Celery retries, unless this is the
    final attempt; every other failure marks the run rejected with flag processing_error."""
    run = await res.db.runs.find_one({"_id": run_id})
    if run is None or run.get("status") != "processing":
        return  # unknown, or already processed (task redelivered): nothing to do
    try:
        await _process(res, run)
    except RETRYABLE as e:
        if not final:
            raise
        log.error("processing_gave_up", extra={"run_id": run_id, "error": type(e).__name__})
        await _fail(res, run_id)
    except Exception:  # noqa: BLE001
        log.exception("processing_failed", extra={"run_id": run_id})
        await _fail(res, run_id)


async def _fail(res: Resources, run_id: str) -> None:
    flags = [{"code": "processing_error", "severity": "hard", "detail": "processing failed"}]
    await res.db.runs.update_one(
        {"_id": run_id, "status": "processing"},
        {"$set": {"status": "rejected", "flags": flags, "review": "awaiting", "processed_at": res.clock()}},
    )
    # keep the GPS only until it has been looked at (TTL), not forever
    await res.db.run_fixes.update_one(
        {"_id": run_id}, {"$set": {"expire_at": expiry(res, res.settings.fixes_retention_days)}}
    )


async def _process(res: Resources, run: dict) -> None:
    db, run_id, user_id = res.db, run["_id"], run["user_id"]
    user = await db.users.find_one({"_id": user_id})
    if user is None or user.get("deleting"):
        return  # the account is going away: claim nothing (DELETE /me removes the run)
    fx = await db.run_fixes.find_one({"_id": run_id})
    if fx is None:
        raise ValueError("run has no stored fixes")
    processed = eng.process_run(fx["fixes"])
    # A run from Strava keeps its route whatever the verdict: its owner sees it on their own run (docs/STRAVA.md).
    keep_route = processed.status == "accepted" or run.get("source") == "strava"
    route = runview.route_from_fixes(fx["fixes"]) if keep_route else None

    claimed = taken = 0
    changes: list[dict] = []
    credit = eng.effort_credit(processed.moving_seconds, len(processed.cells)) if processed.cells else 0.0
    if run.get("no_claims"):  # an imported Strava run while LOOPRUN_STRAVA_CLAIMS is off: owner-only, no cells
        credit = 0.0
    if processed.cells and credit > 0:  # zero credit would only refresh the grace period for free
        # the run is finished (and its plan deleted) inside the lock, so a second worker holding the same run
        # can never plan it again after the first one is done
        claim = await _claim_cells(res, run, processed, credit, route)
        if claim["skipped"]:
            return
        claimed, taken, changes = claim["claimed"], claim["taken"], claim["changes"]
    else:
        await _finish(res, run_id, processed, 0, 0, [], route)
    await publish_changes(res.redis, changes)
    log.info(
        "run_processed",
        extra={
            "run_id": run_id,
            "status": processed.status,
            "cells": len(processed.cells),
            "claimed": claimed,
            "taken": taken,
            "flags": [f["code"] for f in processed.flags],
        },
    )


async def _finish(
    res: Resources,
    run_id: str,
    processed: eng.ProcessedRun,
    claimed: int,
    taken: int,
    claimed_cells: list[str] | None = None,
    route: list[list[float]] | None = None,
) -> None:
    """Write the result into the run, drop or age the raw GPS, and delete the claim plan (it names other users)."""
    db = res.db
    status = processed.status
    update: dict[str, Any] = {
        "status": status,
        "distance_m": processed.distance_m,
        "moving_seconds": processed.moving_seconds,
        "loops": processed.loops,
        "flags": processed.flags,
        "cells": processed.cells,
        "cells_claimed": claimed,
        "cells_taken_from_others": taken,
        "review": "awaiting" if status != "accepted" else None,
        "processed_at": res.clock(),
    }
    if status == "accepted" and claimed_cells is not None:
        update["claimed_cells"] = claimed_cells  # only accepted runs; never sent to clients (feed card rules)
    if route is not None:
        # design v2 (WP4): kept only so the owner can choose to share it; served trimmed and only when shared.
        # _process passes a route only for accepted runs, and for Strava runs (shown to their owner only).
        update["route"] = route
    await db.runs.update_one({"_id": run_id}, {"$set": update})
    if status == "accepted":
        await db.run_fixes.delete_one({"_id": run_id})  # clean runs: raw GPS goes at once
    else:
        await db.run_fixes.update_one(
            {"_id": run_id}, {"$set": {"expire_at": expiry(res, res.settings.fixes_retention_days)}}
        )
    await db.run_claims.delete_one({"_id": run_id})


async def _claim_cells(
    res: Resources, run: dict, processed: eng.ProcessedRun, credit: float, route: list[list[float]] | None = None
) -> dict:
    s = res.settings
    # Lock order: the user's lock first (serialises with that user's account deletion), then one lock per H3
    # resolution-5 region of the claimed cells, sorted. Runs in different regions do not wait for each other.
    regions = sorted({eng.region_of(c, REGION_RES) for c in processed.cells})
    keys = [user_key(run["user_id"]), *(region_key(r) for r in regions)]
    skipped = {"skipped": True, "claimed": 0, "taken": 0, "changes": []}
    async with LockSet(res.redis, keys, ttl_s=s.processing_lock_seconds, wait_s=s.processing_lock_wait_seconds) as lock:
        user = await res.db.users.find_one({"_id": run["user_id"]})
        if user is None or user.get("deleting"):  # re-checked inside the lock: DELETE /me may have started
            return skipped
        current = await res.db.runs.find_one({"_id": run["_id"]}, {"status": 1})
        if current is None or current.get("status") != "processing":
            return skipped  # another worker finished this run while we waited for the lock
        plan = await res.db.run_claims.find_one({"_id": run["_id"]})
        if plan is None:
            plan = await _plan(res, run, processed, credit)
        if not plan["applied"]:
            for o in plan["outcomes"]:
                lock.check()
                await _apply(res.db, plan["user_id"], o)
            # keep only what a redelivery needs (counts and the changes to publish), not the per-cell outcomes
            await res.db.run_claims.update_one(
                {"_id": run["_id"]},
                {
                    "$set": {"applied": True, "refs": _refs(plan["changes"], plan["user_id"])},
                    "$unset": {"outcomes": ""},
                },
            )
        lock.check()
        # one "cells taken" notification per victim, written inside the lock and before the run is finished (a crash
        # after _finish would lose it); idempotent, so a redelivery repeats it harmlessly
        await notify_cells_taken(res, run["_id"], plan["user_id"])
        await _finish(res, run["_id"], processed, plan["claimed"], plan["taken"], plan.get("claimed_cells"), route)
        return {"skipped": False, "claimed": plan["claimed"], "taken": plan["taken"], "changes": plan["changes"]}


def _refs(changes: list[dict], run_user: str) -> list[str]:
    return sorted({c["new_owner"] for c in changes if c["new_owner"]} - {run_user})


async def _plan(res: Resources, run: dict, processed: eng.ProcessedRun, credit: float) -> dict:
    """Decide the outcome for every cell and store it (absolute values) before anything is written."""
    db, s = res.db, res.settings
    user_id, cells = run["user_id"], processed.cells
    delay_ms = s.publish_delay_seconds * 1000
    now = res.clock()
    powers: dict[str, dict[str, tuple[float, int]]] = {}
    for _attempt in range(2):
        powers = {c: {} for c in cells}
        async for d in db.cell_power.find({"cell": {"$in": cells}}):
            powers[d["cell"]][d["user_id"]] = (d["power"], d["updated_at"])
        if not await settle_expired(db, {u for p in powers.values() for u in p} | {user_id}, now):
            break
    cell_docs = {d["_id"]: d async for d in db.cells.find({"_id": {"$in": cells}})}
    freezes = await active_freezes(db, {u for p in powers.values() for u in p} | {user_id}, now)

    outcomes: list[dict] = []
    claimed = taken = 0
    claimed_cells: list[str] = []
    for cell in cells:
        doc = cell_docs.get(cell)
        current = doc["owner_id"] if doc else None
        out = eng.apply_claim(cell, powers[cell], current, user_id, credit, now, freezes)
        p, t = out.powers[user_id]
        lat, lng = eng.cell_centre(cell)
        changed = out.changed and out.new_owner is not None
        if out.new_owner == user_id:
            claimed += 1
            claimed_cells.append(cell)
            if changed and current is not None:
                taken += 1
        outcomes.append(
            {
                "cell": cell,
                "p": p,
                "t": t,
                "lat": lat,
                "lng": lng,
                "owner": out.new_owner,
                "prev_owner": current,  # the owner before this claim (battle events, Phase 1a 0.4)
                "changed": changed,
                "reveal_at": now + delay_ms,
                "fields": change_fields(doc, out.new_owner, now, delay_ms) if changed else None,
            }
        )
    # K-anonymity of the neighbourhood of every cell that flips from another user, fixed now (one batched call).
    # The taker counts: after this claim they hold power around the cell, exactly as GET /cells will see it.
    flips = [o for o in outcomes if o["changed"] and o["prev_owner"] not in (None, user_id)]
    neigh = await _users_in_neighbourhoods(db, [o["cell"] for o in flips], s.privacy_ring) if flips else {}
    expire_at = datetime.fromtimestamp(now / 1000, UTC) + timedelta(days=s.battle_retention_days)
    for o in outcomes:
        o["event"] = None
        if o["cell"] in neigh:
            o["event"] = {
                "_id": f"{run['_id']}:{o['cell']}",
                "run_id": run["_id"],
                "cell": o["cell"],
                "at": now,
                "taker_id": user_id,
                "victim_id": o["prev_owner"],
                "k_ok": len(neigh[o["cell"]] | {user_id}) >= s.privacy_min_users,
                "expire_at": expire_at,
            }
    changes = [
        {"cell": o["cell"], "new_owner": o["owner"], "reveal_at": o["reveal_at"]} for o in outcomes if o["changed"]
    ]
    # `refs`: every other user this plan names (indexed), so account deletion can find and scrub the plans
    refs = {o["owner"] for o in outcomes if o["owner"]}
    for o in outcomes:
        if o["fields"]:
            refs |= {o["fields"][k] for k in ("owner_id", "public_owner_id", "pending_owner_id") if o["fields"][k]}
    plan = {
        "_id": run["_id"],
        "user_id": user_id,
        "applied": False,
        "claimed": claimed,
        "taken": taken,
        "claimed_cells": claimed_cells,
        "outcomes": outcomes,
        "changes": changes,
        "refs": sorted((refs | {o["prev_owner"] for o in outcomes if o["prev_owner"]}) - {user_id}),
        "created_at": now,
        "expire_at": expiry(res, s.fixes_retention_days),  # backstop: a plan normally dies with its run
    }
    try:
        await db.run_claims.insert_one(plan)
    except DuplicateKeyError:  # another attempt planned first: use its plan
        plan = await db.run_claims.find_one({"_id": run["_id"]})
    return plan


async def _apply(db: Any, user_id: str, o: dict) -> None:
    """Idempotent, guarded absolute writes: an older plan never overwrites newer data."""
    cell = o["cell"]
    r = await db.cell_power.update_one(
        {"cell": cell, "user_id": user_id, "updated_at": {"$lte": o["t"]}},
        # ref_power: the power right after this claim. Strength (D10) is measured against it, so a freeze that
        # rebases `power` does not make a weak hold look full again.
        {"$set": {"power": o["p"], "ref_power": o["p"], "updated_at": o["t"]}},
    )
    if r.matched_count == 0:
        try:
            await db.cell_power.insert_one(
                {"cell": cell, "user_id": user_id, "power": o["p"], "ref_power": o["p"], "updated_at": o["t"]}
            )
        except DuplicateKeyError:
            pass  # a newer row exists
    if o["changed"]:
        fields = o["fields"]
        r = await db.cells.update_one({"_id": cell, "changed_at": {"$lte": fields["changed_at"]}}, {"$set": fields})
        written = r.matched_count > 0
        if not written:
            try:
                await db.cells.insert_one({"_id": cell, "lat": o["lat"], "lng": o["lng"], **fields})
                written = True
            except DuplicateKeyError:
                pass  # a newer plan already holds the cell: this flip never happened, so no battle row either
        event = o.get("event")
        if event and written:
            # One durable row per flip from another user (the source of battles and rivals), keyed by run and
            # cell and planned with the claim, so a redelivered run writes it exactly once.
            doc = dict(event)
            await db.battle_events.update_one({"_id": doc.pop("_id")}, {"$setOnInsert": doc}, upsert=True)


# ------------------------------------------------------------------ account deletion
DELETE_ATTEMPTS = 5


async def _user_regions(db: Any, user_id: str) -> list[str]:
    """Regions holding anything of this user: power rows, and cells they own or show (a half-finished earlier
    attempt may already have deleted the power rows while cells still point at the user)."""
    cells: set[str] = set()
    async for d in db.cell_power.find({"user_id": user_id}, {"cell": 1}):
        cells.add(d["cell"])
    q = {"$or": [{"owner_id": user_id}, {"public_owner_id": user_id}, {"pending_owner_id": user_id}]}
    async for d in db.cells.find(q, {"_id": 1}):
        cells.add(d["_id"])
    return sorted({eng.region_of(c, REGION_RES) for c in cells})


async def delete_account(res: Resources, user_id: str) -> None:
    """Resumable account deletion.

    1. mark the user `deleting`: no new uploads, and workers skip claiming for them (re-checked inside the lock);
    2. take the user's lock (waits for a claim in flight), then the region locks of everything they hold
       (bounded wait, a few attempts); hand over / clear their cells and delete their cell_power;
    3. delete runs, raw fixes, claim plans and the reports they filed;
    4. delete the user document LAST.
    Any failure leaves the user in `deleting`; the token still works for DELETE /me, so calling it again finishes.
    """
    db, s = res.db, res.settings
    # deleting_since keeps the FIRST attempt's time ($min), so the deletion sweeper can find accounts whose
    # owner never repeated an interrupted DELETE /me (app uninstalled, phone lost).
    await db.users.update_one({"_id": user_id}, {"$set": {"deleting": True}, "$min": {"deleting_since": res.clock()}})
    await publish_user_deleted(res.redis, user_id)  # open WebSockets of this user close now
    changes: list[dict] = []
    ukey = user_key(user_id)
    async with LockSet(
        res.redis, [ukey], ttl_s=s.processing_lock_seconds, wait_s=s.delete_lock_wait_seconds
    ) as user_lock:
        # With the user lock held no claim of theirs is in flight and none can start (they see `deleting`),
        # so the regions found below are stable. Their locks are taken on top, in sorted order.
        for attempt in range(DELETE_ATTEMPTS):
            keys = [region_key(r) for r in await _user_regions(db, user_id)]
            try:
                async with LockSet(
                    res.redis, keys, ttl_s=s.processing_lock_seconds, wait_s=s.delete_lock_wait_seconds
                ) as region_locks:

                    def still_held(a=user_lock, b=region_locks) -> None:
                        a.check()
                        b.check()

                    changes = await _reassign_cells(res, user_id, still_held)
                break
            except LockTimeout:
                if attempt == DELETE_ATTEMPTS - 1:
                    raise
    await db.run_fixes.delete_many({"user_id": user_id})
    await db.run_claims.delete_many({"user_id": user_id})
    await scrub_claim_plans(db, user_id)  # plans of OTHER users' in-flight runs may still name this user
    await db.runs.delete_many({"user_id": user_id})
    await db.reports.delete_many({"reporter_id": user_id})
    await db.strava_activities.delete_many({"user_id": user_id})
    await db.strava_connections.delete_one({"_id": user_id})  # the tokens go; Strava access ends with the account
    await delete_social_data(db, user_id)
    await db.users.delete_one({"_id": user_id})
    # Repeat-safe sweep: a follow, kudos or comment that raced with the steps above (it passed its own visibility
    # check just before the account was marked `deleting`) is removed now that the user document is gone.
    await delete_social_data(db, user_id)
    await purge_redis(res.redis, user_id)
    await publish_changes(res.redis, changes)
    await publish_user_deleted(res.redis, user_id)
    log.info("account_deleted", extra={"cells_reassigned": len(changes)})


async def _del_follows(db: Any, u: str) -> None:
    await db.follows.delete_many({"$or": [{"follower_id": u}, {"followee_id": u}]})


async def _del_kudos(db: Any, u: str) -> None:
    await db.kudos.delete_many({"$or": [{"user_id": u}, {"run_owner_id": u}]})


async def _del_comments(db: Any, u: str) -> None:
    await db.comments.delete_many({"$or": [{"author_id": u}, {"run_owner_id": u}]})


async def _del_notifications(db: Any, u: str) -> None:
    await db.notifications.delete_many({"$or": [{"user_id": u}, {"actor_id": u}]})


async def _del_battle_events(db: Any, u: str) -> None:
    await db.battle_events.delete_many({"taker_id": u})  # their takes leave other people's history and take-back
    await db.battle_events.update_many({"victim_id": u}, {"$set": {"victim_id": None}})  # the taker's counts survive


async def _del_blocks(db: Any, u: str) -> None:
    await db.blocks.delete_many({"$or": [{"blocker_id": u}, {"blocked_id": u}]})


# Phase 1a data of a deleted account (docs/PHASE1_SPEC.md 9). Every step is delete_many/update_many: safe to repeat.
SOCIAL_STEPS = {
    "follows": _del_follows,
    "kudos": _del_kudos,
    "comments": _del_comments,
    "notifications": _del_notifications,
    "battle_events": _del_battle_events,
    "blocks": _del_blocks,
}


async def delete_social_data(db: Any, user_id: str) -> None:
    for step in SOCIAL_STEPS.values():
        await step(db, user_id)


async def scrub_claim_plans(db: Any, user_id: str) -> None:
    """Remove a deleted user's id from the claim plans of other users' runs that are still in flight (the plans of
    finished runs no longer exist). The numbers stay, so an interrupted run can still be completed exactly once."""

    def clear(v: Any) -> Any:
        return None if v == user_id else v

    async for plan in db.run_claims.find({"refs": user_id}):
        for o in plan.get("outcomes", []):
            o["owner"] = clear(o["owner"])
            o["prev_owner"] = clear(o.get("prev_owner"))
            if o.get("event") and o["event"]["victim_id"] == user_id:
                o["event"] = None  # the victim is gone: no battle row names them
            for k in ("owner_id", "public_owner_id", "pending_owner_id"):
                if o.get("fields"):
                    o["fields"][k] = clear(o["fields"][k])
        for c in plan.get("changes", []):
            c["new_owner"] = clear(c["new_owner"])
        plan["refs"] = [r for r in plan["refs"] if r != user_id]
        await db.run_claims.replace_one({"_id": plan["_id"], "applied": plan["applied"]}, plan)


async def purge_redis(redis: Any, user_id: str) -> None:
    """Redis holds the id too: rate-limit counters, socket registry, and cached leaderboard counts (keyed by user)."""
    keys = [k async for k in redis.scan_iter(match=f"looprun:*{user_id}*", count=500)]
    keys += [k async for k in redis.scan_iter(match="looprun:leaderboard:*", count=500)]
    for k in keys:
        if ":lock:" not in k:  # locks are released by their holders; deleting one would break them
            await redis.delete(k)


async def sweep_stuck_runs(res: Resources, enqueue: Callable[[str], None], older_than_s: float | None = None) -> int:
    """Re-enqueue runs that sit in `processing` longer than `older_than_s` (default stuck_run_seconds): the process
    died between the insert and the enqueue, or the queue lost the message. Processing is idempotent per run id,
    so a spurious re-enqueue is harmless. Returns how many runs were re-enqueued."""
    db, s = res.db, res.settings
    now = res.clock()
    cutoff = now - int((s.stuck_run_seconds if older_than_s is None else older_than_s) * 1000)
    q = {
        "status": "processing",
        "received_at": {"$lt": cutoff},
        "$or": [{"last_enqueued_at": {"$exists": False}}, {"last_enqueued_at": {"$lt": cutoff}}],
    }
    n = 0
    for run in [r async for r in db.runs.find(q).limit(500)]:
        try:
            await asyncio.to_thread(enqueue, run["_id"])
            await db.runs.update_one({"_id": run["_id"]}, {"$set": {"last_enqueued_at": now}})
            n += 1
        except Exception:  # noqa: BLE001 - one bad message must not stop the sweep; the next sweep tries again
            log.exception("sweep_enqueue_failed", extra={"run_id": run["_id"]})
    if n:
        log.warning("stuck_runs_requeued", extra={"count": n})
    return n


async def sweep_stuck_deletions(res: Resources, older_than_s: float | None = None) -> int:
    """Finish account deletions that were interrupted (DELETE /me answered 503) and never repeated: accounts in
    `deleting` for longer than `older_than_s` (default stuck_deletion_seconds). delete_account is resumable, so
    this is the same call the app would have repeated. One failing account does not stop the others; the next
    sweep tries it again. Returns how many accounts were finished."""
    s = res.settings
    cutoff = res.clock() - int((s.stuck_deletion_seconds if older_than_s is None else older_than_s) * 1000)
    q = {
        "deleting": True,
        "$or": [{"deleting_since": {"$lt": cutoff}}, {"deleting_since": {"$exists": False}}],
    }
    ids = [u["_id"] async for u in res.db.users.find(q, {"_id": 1}).limit(50)]
    done = 0
    for user_id in ids:
        try:
            await delete_account(res, user_id)
            done += 1
        except Exception:  # noqa: BLE001 - lock contention or a database hiccup: the next sweep retries
            log.warning("sweep_delete_failed", extra={"user_id": user_id}, exc_info=True)
    if done:
        log.warning("stuck_deletions_finished", extra={"count": done})
    return done


async def _reassign_cells(res: Resources, user_id: str, check: Callable[[], None]) -> list[dict]:
    """Give each cell the user owned (or showed) to the strongest remaining user by faded power, else drop it."""
    db = res.db
    now = res.clock()
    delay_ms = res.settings.publish_delay_seconds * 1000
    changes: list[dict] = []
    await db.cell_power.delete_many({"user_id": user_id})
    q = {"$or": [{"owner_id": user_id}, {"public_owner_id": user_id}, {"pending_owner_id": user_id}]}
    affected = [d async for d in db.cells.find(q)]
    ids = [d["_id"] for d in affected]
    powers: dict[str, list[dict]] = {}
    for _attempt in range(2):
        powers = {c: [] for c in ids}
        async for d in db.cell_power.find({"cell": {"$in": ids}}):
            powers[d["cell"]].append(d)
        if not await settle_expired(db, {d["user_id"] for ds in powers.values() for d in ds}, now):
            break
    freezes = await active_freezes(db, {d["user_id"] for ds in powers.values() for d in ds}, now)
    for doc in affected:
        check()
        cid = doc["_id"]
        best, best_p = None, -1.0
        for d in powers[cid]:
            fp = eng.faded_power(d["user_id"], d["power"], d["updated_at"], now, freezes.get(d["user_id"]))
            if fp > best_p:
                best, best_p = d["user_id"], fp
        if best is None:
            await db.cells.delete_one({"_id": cid})
            changes.append({"cell": cid, "new_owner": None, "reveal_at": now})
            continue
        new_owner = doc["owner_id"] if doc["owner_id"] != user_id else best
        await db.cells.update_one(
            {"_id": cid},
            {
                "$set": {
                    "owner_id": new_owner,
                    "public_owner_id": None,
                    "pending": True,
                    "pending_owner_id": new_owner,
                    "pending_at": now,
                    "changed_at": now,
                }
            },
        )
        changes.append({"cell": cid, "new_owner": new_owner, "reveal_at": now + delay_ms})
    return changes
