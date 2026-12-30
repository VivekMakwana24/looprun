"""A small Strava API client (OAuth, activities, streams, push subscription).

Only ids and tokens go out; nothing about the user is sent to Strava but their own tokens. Blocking `requests` calls
run in a thread. Tests install a fake with set_strava_client().
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
from collections.abc import Callable
from typing import Any

import requests

from .config import Settings

USER_AGENT = "looprun-server"


class StravaError(Exception):
    """Strava refused the call for good (bad request, unknown activity handled separately)."""


class StravaUnauthorized(StravaError):
    """The athlete's token is no longer valid (revoked, or the refresh token was replaced)."""


class StravaRetryable(Exception):
    """Rate limit, Strava 5xx or a network problem: try again later."""


class StravaClient:
    def __init__(self, settings: Settings):
        self.s = settings

    # ------------------------------------------------------------------ plumbing
    def _call(self, method: str, url: str, **kw: Any) -> requests.Response:
        try:
            r = requests.request(
                method, url, timeout=self.s.strava_http_timeout_seconds, headers={"User-Agent": USER_AGENT,
                                                                                  **kw.pop("headers", {})}, **kw
            )
        except requests.RequestException as e:
            raise StravaRetryable(type(e).__name__) from None
        if r.status_code == 429 or r.status_code >= 500:
            raise StravaRetryable(f"HTTP {r.status_code}")
        if r.status_code == 401:
            raise StravaUnauthorized("HTTP 401")
        return r

    async def _json(self, method: str, url: str, ok: tuple[int, ...] = (200, 201), **kw: Any) -> Any:
        r = await asyncio.to_thread(self._call, method, url, **kw)
        if r.status_code not in ok:
            raise StravaError(f"HTTP {r.status_code}")
        return r.json() if r.content else None

    def _bearer(self, token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}

    # ------------------------------------------------------------------ OAuth
    async def exchange_code(self, code: str) -> dict:
        return await self._json(
            "POST",
            f"{self.s.strava_oauth_url}/token",
            data={
                "client_id": self.s.strava_client_id,
                "client_secret": self.s.strava_client_secret,
                "code": code,
                "grant_type": "authorization_code",
            },
        )

    async def refresh(self, refresh_token: str) -> dict:
        try:
            return await self._json(
                "POST",
                f"{self.s.strava_oauth_url}/token",
                data={
                    "client_id": self.s.strava_client_id,
                    "client_secret": self.s.strava_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        except StravaError as e:  # 400: the refresh token is no longer valid
            raise StravaUnauthorized(str(e)) from None

    async def deauthorize(self, access_token: str) -> None:
        try:
            await self._json("POST", f"{self.s.strava_oauth_url}/deauthorize", ok=(200, 401),
                             data={"access_token": access_token})
        except (StravaError, StravaRetryable):
            pass  # best effort: the athlete can always revoke the app in Strava's settings

    # ------------------------------------------------------------------ data
    async def get_activity(self, token: str, activity_id: int) -> dict | None:
        """The activity, or None when it does not exist (any more) or is not visible to this token."""
        r = await asyncio.to_thread(
            self._call, "GET", f"{self.s.strava_api_url}/activities/{int(activity_id)}", headers=self._bearer(token)
        )
        if r.status_code in (403, 404):
            return None
        if r.status_code != 200:
            raise StravaError(f"HTTP {r.status_code}")
        return r.json()

    async def get_streams(self, token: str, activity_id: int) -> dict:
        """{'latlng': [[lat, lng], ...], 'time': [seconds from start, ...]}; empty lists when there is no GPS."""
        r = await asyncio.to_thread(
            self._call,
            "GET",
            f"{self.s.strava_api_url}/activities/{int(activity_id)}/streams",
            headers=self._bearer(token),
            params={"keys": "latlng,time", "key_by_type": "true"},
        )
        if r.status_code == 404:
            return {"latlng": [], "time": []}
        if r.status_code != 200:
            raise StravaError(f"HTTP {r.status_code}")
        body = r.json()
        if isinstance(body, list):  # key_by_type ignored: a list of {type, data}
            body = {s.get("type"): s for s in body if isinstance(s, dict)}
        return {k: (body.get(k) or {}).get("data") or [] for k in ("latlng", "time")}

    async def list_activities(self, token: str, after_s: int, per_page: int) -> list[dict]:
        out = await self._json(
            "GET",
            f"{self.s.strava_api_url}/athlete/activities",
            headers=self._bearer(token),
            params={"after": int(after_s), "per_page": max(1, min(per_page, 200)), "page": 1},
        )
        return out if isinstance(out, list) else []

    # ------------------------------------------------------------------ push subscription (one per app)
    async def list_subscriptions(self) -> list[dict]:
        out = await self._json(
            "GET",
            f"{self.s.strava_api_url}/push_subscriptions",
            params={"client_id": self.s.strava_client_id, "client_secret": self.s.strava_client_secret},
        )
        return out if isinstance(out, list) else []

    async def create_subscription(self, callback_url: str, verify_token: str) -> dict:
        return await self._json(
            "POST",
            f"{self.s.strava_api_url}/push_subscriptions",
            data={
                "client_id": self.s.strava_client_id,
                "client_secret": self.s.strava_client_secret,
                "callback_url": callback_url,
                "verify_token": verify_token,
            },
        )

    async def delete_subscription(self, sub_id: int) -> None:
        await self._json(
            "DELETE",
            f"{self.s.strava_api_url}/push_subscriptions/{int(sub_id)}",
            ok=(200, 204),
            params={"client_id": self.s.strava_client_id, "client_secret": self.s.strava_client_secret},
        )


_factory: Callable[[Settings], Any] | None = None


def set_strava_client(factory: Callable[[Settings], Any] | None) -> None:
    global _factory
    _factory = factory


def strava_client(settings: Settings) -> Any:
    return (_factory or StravaClient)(settings)


def verify_token(settings: Settings) -> str:
    """The webhook's verify token: the configured one, else an HMAC of the JWT secret (stable across restarts)."""
    if settings.strava_verify_token:
        return settings.strava_verify_token
    return hmac.new(settings.jwt_secret.encode(), b"looprun-strava-webhook", hashlib.sha256).hexdigest()[:32]


def webhook_url(settings: Settings) -> str:
    return f"{settings.base_url}/v1/strava/webhook"


def redirect_url(settings: Settings) -> str:
    return f"{settings.base_url}/v1/strava/callback"
