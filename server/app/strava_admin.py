"""Strava push subscription, run once on the server after the Strava app's id and secret are in .env.

    docker compose -f docker-compose.prod.yml exec -T api python -m app.strava_admin ensure-subscription
    docker compose -f docker-compose.prod.yml exec -T api python -m app.strava_admin show

Strava allows one subscription per app. `ensure-subscription` creates it when there is none (Strava then calls
GET /v1/strava/webhook on this server, which must be up), and prints its id. Never prints the client secret.
"""

from __future__ import annotations

import asyncio
import sys

from .config import get_settings
from .strava_client import StravaError, StravaRetryable, strava_client, verify_token, webhook_url


async def _main(cmd: str) -> int:
    s = get_settings()
    if not s.strava_enabled:
        print("Strava is not set up: LOOPRUN_STRAVA_CLIENT_ID, LOOPRUN_STRAVA_CLIENT_SECRET and LOOPRUN_DOMAIN needed.")
        return 2
    client = strava_client(s)
    want = webhook_url(s)
    try:
        subs = await client.list_subscriptions()
        if cmd == "show":
            for sub in subs:
                print(f"subscription {sub.get('id')}: {sub.get('callback_url')}")
            print("none" if not subs else "")
            return 0
        for sub in subs:
            if sub.get("callback_url") == want:
                print(f"OK: subscription {sub.get('id')} already sends events to {want}")
                return 0
        if subs:
            other = subs[0]
            print(f"Strava already sends this app's events to {other.get('callback_url')}", end=" ")
            print(f"(subscription {other.get('id')}).")
            print("Delete it in that server or with Strava's API first; nothing was changed.")
            return 1
        created = await client.create_subscription(want, verify_token(s))
        print(f"OK: created subscription {created.get('id')} for {want}")
        return 0
    except (StravaError, StravaRetryable) as e:
        print(f"Strava refused: {e}")
        return 1


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd not in ("show", "ensure-subscription"):
        print(__doc__)
        sys.exit(2)
    sys.exit(asyncio.run(_main(cmd)))


if __name__ == "__main__":
    main()
