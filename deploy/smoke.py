#!/usr/bin/env python3
"""End-to-end smoke test of a running LoopRun server. Standard library only.

Public checks (safe against production, change nothing):
    python3 deploy/smoke.py https://api.example.com
    python3 deploy/smoke.py https://api.example.com --site     # also the privacy, terms and deletion pages

Full game flow with the dev login (only servers with LOOPRUN_DEV_AUTH=1, e.g. docker-compose.yml; production
refuses dev logins): sign in, upload a closed loop, wait until it is accepted, see the cells on the map, read
profile, feed, leaderboard and notifications, then delete the account again.
    python3 deploy/smoke.py http://localhost:8000 --dev-login

Exit code 0 when every check passed; each check prints one line.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import ssl
import sys
import time
import urllib.error
import urllib.request
import uuid

FAILED: list[str] = []


def call(
    base: str,
    method: str,
    path: str,
    body: object | None = None,
    token: str | None = None,
):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    req.add_header("User-Agent", "looprun-smoke/1")
    try:
        with urllib.request.urlopen(
            req, timeout=30, context=ssl.create_default_context()
        ) as r:
            raw = r.read()
            return r.status, raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def as_json(raw: bytes):
    try:
        return json.loads(raw or b"null")
    except ValueError:
        return None


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILED.append(name)
    return ok


def public_checks(base: str, site: bool) -> None:
    st, raw, _ = call(base, "GET", "/healthz")
    check(
        "GET /healthz is ok",
        st == 200 and (as_json(raw) or {}).get("status") == "ok",
        f"{st} {raw[:80]!r}",
    )
    st, raw, _ = call(base, "GET", "/v1/healthz")
    check("GET /v1/healthz answers", st == 200, str(st))
    st, _, _ = call(base, "GET", "/v1/me")
    check("GET /v1/me without a token is refused (401)", st == 401, str(st))
    st, _, _ = call(base, "POST", "/v1/auth/google", {"id_token": "not-a-real-token"})
    # 503 would mean LOOPRUN_GOOGLE_CLIENT_ID is missing on the server: Google sign-in could never work.
    check(
        "Google sign-in is configured (a bad token gets 401, not 503)",
        st == 401,
        str(st),
    )
    st, _, _ = call(base, "GET", "/v1/cells?bbox=72.80,19.00,72.90,19.10")
    check("GET /v1/cells needs a token (401)", st == 401, str(st))
    if site:
        for path, needle in (
            ("/legal/privacy", b"Privacy policy"),
            ("/legal/terms", b"Terms of use"),
            ("/delete-account", b"Delete your LoopRun account"),
            ("/assets/delete-account.js", b"/v1/auth/google"),
        ):
            st, raw, _ = call(base, "GET", path)
            check(f"GET {path} serves the page", st == 200 and needle in raw, str(st))


def square_loop(
    lat: float, lng: float, side_m: float = 400.0, speed: float = 3.0, step_s: int = 5
) -> list[dict]:
    """A closed square at running pace that ends where it started, timed so that it finished just now."""
    dlat = side_m / 111_320.0
    dlng = side_m / (111_320.0 * math.cos(math.radians(lat)))
    corners = [
        (lat, lng),
        (lat + dlat, lng),
        (lat + dlat, lng + dlng),
        (lat, lng + dlng),
        (lat, lng),
    ]
    pts: list[tuple[float, float]] = []
    for (a, b), (c, d) in itertools.pairwise(corners):
        seg = math.hypot(
            (c - a) * 111_320.0, (d - b) * 111_320.0 * math.cos(math.radians(lat))
        )
        n = max(1, round(seg / (speed * step_s)))
        pts += [(a + (c - a) * i / n, b + (d - b) * i / n) for i in range(n)]
    pts.append(corners[-1])
    t0 = int(time.time() * 1000) - len(pts) * step_s * 1000 - 60_000
    return [
        {
            "lat": p[0],
            "lng": p[1],
            "t": t0 + i * step_s * 1000,
            "acc": 5.0,
            "mock": False,
        }
        for i, p in enumerate(pts)
    ]


def straight_run(
    lat: float, lng: float, km: float = 1.5, speed: float = 3.0
) -> list[dict]:
    """A one-way run north that never closes a loop; every other fix has 40 m accuracy."""
    n = round(km * 1000 / (speed * 5))
    t0 = int(time.time() * 1000) - n * 5000 - 30_000
    return [
        {
            "lat": lat + speed * 5 * i / 111_320.0,
            "lng": lng,
            "t": t0 + i * 5000,
            "acc": 40.0 if i % 2 else 6.0,
            "mock": False,
        }
        for i in range(n + 1)
    ]


def upload_and_wait(base: str, tok: str, fixes: list[dict]) -> tuple[int, dict]:
    run_id = str(uuid.uuid4())
    body = {
        "id": run_id,
        "started_at": fixes[0]["t"],
        "ended_at": fixes[-1]["t"],
        "fixes": fixes,
    }
    st, _, _ = call(base, "POST", "/v1/runs", body, tok)
    run: dict = {}
    for _ in range(60):
        _, raw, _ = call(base, "GET", f"/v1/runs/{run_id}", token=tok)
        run = as_json(raw) or {}
        if run.get("status") != "processing":
            break
        time.sleep(1)
    return st, run


def dev_flow(base: str, lat: float, lng: float) -> None:
    name = "smoke" + uuid.uuid4().hex[:6]
    st, raw, _ = call(base, "POST", "/v1/auth/google", {"id_token": f"dev:{name}"})
    session = as_json(raw) or {}
    if not check(
        "dev sign-in returns a session",
        st == 200 and "access_token" in session,
        f"{st} {raw[:120]!r}",
    ):
        return
    tok = session["access_token"]
    try:
        st, raw, _ = call(base, "GET", "/v1/me", token=tok)
        check(
            "GET /v1/me",
            st == 200 and ((as_json(raw) or {}).get("user") or {}).get("name") == name,
            f"{st} {raw[:120]!r}",
        )

        fixes = square_loop(lat, lng)
        run_id = str(uuid.uuid4())
        body = {
            "id": run_id,
            "started_at": fixes[0]["t"],
            "ended_at": fixes[-1]["t"],
            "fixes": fixes,
        }
        st, raw, _ = call(base, "POST", "/v1/runs", body, tok)
        check(
            "POST /v1/runs accepts the upload (202)", st == 202, f"{st} {raw[:160]!r}"
        )
        st, raw, _ = call(base, "POST", "/v1/runs", body, tok)
        check("the same upload again is idempotent", st in (200, 202), f"{st}")

        run = {}
        for _ in range(60):
            st, raw, _ = call(base, "GET", f"/v1/runs/{run_id}", token=tok)
            run = as_json(raw) or {}
            if run.get("status") != "processing":
                break
            time.sleep(1)
        claimed = int(run.get("cells_claimed") or 0)
        check(
            "the worker accepts the loop and claims cells",
            run.get("status") == "accepted" and claimed > 0,
            f"status={run.get('status')} cells={claimed} flags={run.get('flags')}",
        )

        pad = 0.01
        bbox = f"{lng - pad},{lat - pad},{lng + pad},{lat + pad}"
        st, raw, _ = call(base, "GET", f"/v1/cells?bbox={bbox}", token=tok)
        cells = (as_json(raw) or {}).get("cells") or []
        mine = [c for c in cells if c.get("mine")]
        check(
            "the claimed cells are on the map as mine",
            st == 200 and len(mine) >= claimed > 0,
            f"{st} mine={len(mine)}",
        )

        st, straight = upload_and_wait(base, tok, straight_run(lat + 0.02, lng))
        dist = float(straight.get("distance_m") or 0)
        check(
            "a run that never closes a loop keeps its distance and time",
            st == 202
            and straight.get("status") == "accepted"
            and dist > 1400
            and int(straight.get("moving_seconds") or 0) > 0
            and int(straight.get("cells_claimed") or 0) == 0,
            f"{st} status={straight.get('status')} distance={dist:.0f} "
            f"moving={straight.get('moving_seconds')} cells={straight.get('cells_claimed')}",
        )

        for path in (
            "/v1/runs",
            "/v1/feed",
            "/v1/leaderboard/weekly",
            "/v1/notifications",
            "/v1/battles/summary",
        ):
            st, raw, _ = call(base, "GET", path, token=tok)
            check(f"GET {path}", st == 200, f"{st} {raw[:120]!r}")
    finally:
        st, _, _ = call(base, "DELETE", "/v1/me", token=tok)
        check("DELETE /v1/me removes the test account (204)", st == 204, str(st))
        st, _, _ = call(base, "GET", "/v1/me", token=tok)
        check("the deleted account's token no longer works", st == 401, str(st))


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "base_url", help="server origin, e.g. https://13-205-121-177.sslip.io"
    )
    ap.add_argument(
        "--site",
        action="store_true",
        help="also check the static legal and deletion pages",
    )
    ap.add_argument(
        "--dev-login",
        action="store_true",
        help="run the full game flow with a dev login",
    )
    ap.add_argument(
        "--at",
        default="19.0760,72.8777",
        help="lat,lng of the test loop (default Mumbai)",
    )
    a = ap.parse_args()
    base = a.base_url.rstrip("/")
    public_checks(base, a.site)
    if a.dev_login:
        lat, lng = (float(x) for x in a.at.split(","))
        dev_flow(base, lat, lng)
    print(
        f"\n{'ALL PASSED' if not FAILED else str(len(FAILED)) + ' FAILED: ' + ', '.join(FAILED)}"
    )
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
