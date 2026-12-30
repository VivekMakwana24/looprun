"""Strava routes (docs/STRAVA.md).

- GET    /v1/strava           the caller's connection
- POST   /v1/strava/connect   a one-time Strava authorization link (the app opens it in the browser)
- GET    /v1/strava/callback  Strava sends the browser back here; tokens are stored, recent runs imported
- DELETE /v1/strava           disconnect: Strava access revoked, imported runs removed
- GET    /v1/strava/webhook   Strava's subscription check (echo hub.challenge)
- POST   /v1/strava/webhook   Strava events (ids only): queued, answered at once (Strava waits 2 seconds at most)
"""

from __future__ import annotations

import asyncio
import hmac
import html
import logging
import secrets
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import auth, strava_sync
from .api import errs
from .ratelimit import hit_rate_limit
from .resources import Resources
from .strava_client import StravaError, StravaRetryable, redirect_url, strava_client, verify_token

log = logging.getLogger("looprun.strava_api")
router = APIRouter(prefix="/v1/strava")

STATE_PREFIX = "strava_state:"
SCOPE = "read,activity:read_all"  # read_all: runs set to "Only you" on Strava come in too
CONNECT_RATE = 10  # connect links per user per hour
PAGE_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def _enabled(res: Resources) -> None:
    if not res.settings.strava_enabled:
        raise HTTPException(503, "Strava sync is not set up on this server")


@router.get("", responses=errs(401, 403))
async def strava_status(user: dict = Depends(auth.current_user), res: Resources = Depends(auth.get_res)) -> dict:
    return await strava_sync.status_of(res, user["_id"])


@router.post("/connect", responses=errs(401, 403, 429, 503))
async def strava_connect(user: dict = Depends(auth.current_user), res: Resources = Depends(auth.get_res)) -> dict:
    _enabled(res)
    s = res.settings
    retry = await hit_rate_limit(res, "strava_connect", user["_id"], CONNECT_RATE, 3600)
    if retry is not None:
        raise HTTPException(429, "Too many attempts", headers={"Retry-After": str(retry)})
    state = secrets.token_urlsafe(24)
    await res.redis.set(STATE_PREFIX + state, user["_id"], ex=s.strava_state_ttl_seconds)
    query = urlencode(
        {
            "client_id": s.strava_client_id,
            "redirect_uri": redirect_url(s),
            "response_type": "code",
            "approval_prompt": "auto",
            "scope": SCOPE,
            "state": state,
        }
    )
    # The mobile endpoint opens the Strava app when it is installed, the website otherwise.
    return {"authorize_url": f"{s.strava_oauth_url}/mobile/authorize?{query}", "expires_in": s.strava_state_ttl_seconds}


def _page(title: str, text: str, status: int = 200) -> HTMLResponse:
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;background:#0d1117;color:#e6edf3;display:flex;min-height:100vh;
align-items:center;justify-content:center;margin:0;padding:24px;text-align:center}}h1{{font-size:22px}}
p{{color:#9da7b3;max-width:360px;line-height:1.5}}</style></head>
<body><main><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p></main></body></html>"""
    return HTMLResponse(
        body, status_code=status, headers={"Content-Security-Policy": PAGE_CSP, "Cache-Control": "no-store",
                                           "Referrer-Policy": "no-referrer"}
    )


@router.get("/callback", include_in_schema=False)
async def strava_callback(
    request: Request,
    state: str = Query("", max_length=200),
    code: str = Query("", max_length=500),
    scope: str = Query("", max_length=500),
    error: str = Query("", max_length=200),
) -> HTMLResponse:
    res: Resources = request.app.state.res
    if not res.settings.strava_enabled:
        return _page("Strava is not set up", "This server cannot connect to Strava yet.", 503)
    user_id = await res.redis.getdel(STATE_PREFIX + state) if state else None
    if not user_id:
        return _page("This link has expired", "Go back to LoopRun and tap Connect Strava again.", 400)
    if error or not code:
        return _page("Strava was not connected", "You can connect any time from your profile in LoopRun.")
    granted = set(scope.split(","))
    if not ({"activity:read", "activity:read_all"} & granted):
        return _page(
            "LoopRun needs to see your activities",
            "Connect again and leave the box for your activities ticked, so your runs can come in.",
        )
    user = await res.db.users.find_one({"_id": user_id}, {"deleting": 1})
    if user is None or user.get("deleting"):
        return _page("This account is gone", "Sign in to LoopRun again.", 400)
    client = strava_client(res.settings)
    try:
        token = await client.exchange_code(code)
        await strava_sync.save_connection(res, user_id, token, scope)
    except ValueError:
        return _page(
            "This Strava account is already connected",
            "It is linked to another LoopRun account. Disconnect it there first.",
            409,
        )
    except (StravaError, StravaRetryable, KeyError, TypeError):
        log.warning("strava_exchange_failed", exc_info=True)
        return _page("Strava did not answer as expected", "Go back to LoopRun and try again in a minute.", 502)
    try:
        from .worker import strava_backfill  # noqa: PLC0415

        await asyncio.to_thread(strava_backfill.delay, user_id)
    except Exception:  # noqa: BLE001 - the connection works; only the import of past runs is missing
        log.exception("strava_backfill_enqueue_failed")
    return _page("Strava is connected", "Go back to LoopRun. Your runs from Strava will show up there in a minute.")


@router.delete("", responses=errs(401, 403))
async def strava_disconnect(user: dict = Depends(auth.current_user), res: Resources = Depends(auth.get_res)) -> dict:
    n = await strava_sync.disconnect(res, strava_client(res.settings), user["_id"], revoke=True)
    return {"connected": False, "removed_runs": n}


# ------------------------------------------------------------------ webhook
@router.get("/webhook", include_in_schema=False)
async def strava_webhook_check(request: Request) -> JSONResponse:
    res: Resources = request.app.state.res
    q = request.query_params
    expected = verify_token(res.settings)
    if q.get("hub.mode") != "subscribe" or not hmac.compare_digest(q.get("hub.verify_token", ""), expected):
        return JSONResponse({"detail": "forbidden"}, status_code=403)
    return JSONResponse({"hub.challenge": q.get("hub.challenge", "")})


def _event(body: Any) -> dict | None:
    if not isinstance(body, dict):
        return None
    try:
        ev = {
            "object_type": str(body["object_type"]),
            "object_id": int(body["object_id"]),
            "aspect_type": str(body["aspect_type"]),
            "owner_id": int(body["owner_id"]),
            "subscription_id": int(body.get("subscription_id") or 0),
            "event_time": int(body.get("event_time") or 0),
            "updates": {str(k)[:40]: str(v)[:200] for k, v in (body.get("updates") or {}).items()},
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if ev["object_type"] not in ("activity", "athlete") or ev["aspect_type"] not in ("create", "update", "delete"):
        return None
    return ev


@router.post("/webhook", include_in_schema=False)
async def strava_webhook(request: Request) -> JSONResponse:
    res: Resources = request.app.state.res
    try:
        ev = _event(await request.json())
    except ValueError:
        ev = None
    if ev is None:
        return JSONResponse({"ok": False}, status_code=400)
    sub = res.settings.strava_subscription_id
    if sub and ev["subscription_id"] != sub:
        return JSONResponse({"ok": True})  # not ours: acknowledged, ignored
    # Strava retries an event it thinks was missed: the same event is queued once.
    key = f"strava_ev:{ev['owner_id']}:{ev['object_type']}:{ev['object_id']}:{ev['aspect_type']}:{ev['event_time']}"
    if not await res.redis.set(key, "1", nx=True, ex=3600):
        return JSONResponse({"ok": True})
    try:
        from .worker import strava_event  # noqa: PLC0415

        await asyncio.to_thread(strava_event.delay, ev)
    except Exception:  # noqa: BLE001
        log.exception("strava_event_enqueue_failed")
        await res.redis.delete(key)
        return JSONResponse({"ok": False}, status_code=503)  # Strava tries again
    return JSONResponse({"ok": True})
