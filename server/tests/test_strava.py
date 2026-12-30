"""Strava sync: connect (OAuth), webhook, import with route and claims, privacy, dedupe, removal (docs/STRAVA.md)."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from app.strava_client import StravaUnauthorized, set_strava_client, verify_token
from app.strava_sync import run_id_for

from .conftest import T0, cells_of, db_run, hdr, login, square_fixes, upload

ATHLETE = 4242
STRAVA = dict(
    strava_client_id="12345",
    strava_client_secret="test-client-secret",
    public_url="https://looprun.example",
)


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeStrava:
    """Stands in for app.strava_client.StravaClient. Activities: id -> (activity dict, fixes)."""

    def __init__(self):
        self.activities: dict[int, tuple[dict, list[dict]]] = {}
        self.calls: list[str] = []
        self.expires_at = T0 // 1000 + 6 * 3600
        self.refresh_fails = False

    def add_run(self, aid: int, fixes: list[dict], sport: str = "Run", name: str = "Morning Run", **extra) -> None:
        act = {
            "id": aid,
            "athlete": {"id": ATHLETE},
            "name": name,
            "sport_type": sport,
            "type": sport,
            "start_date": iso(fixes[0]["t"]),
            "elapsed_time": (fixes[-1]["t"] - fixes[0]["t"]) // 1000,
            "manual": False,
            "trainer": False,
            **extra,
        }
        self.activities[aid] = (act, fixes)

    def _tok(self, access: str = "acc-1", refresh: str = "ref-1") -> dict:
        return {"access_token": access, "refresh_token": refresh, "expires_at": self.expires_at}

    async def exchange_code(self, code: str) -> dict:
        self.calls.append(f"exchange:{code}")
        return {**self._tok(), "athlete": {"id": ATHLETE, "firstname": "Vivek", "lastname": "Makwana"}}

    async def refresh(self, refresh_token: str) -> dict:
        self.calls.append(f"refresh:{refresh_token}")
        if self.refresh_fails:
            raise StravaUnauthorized("HTTP 400")
        return self._tok("acc-2", "ref-2")

    async def deauthorize(self, access_token: str) -> None:
        self.calls.append(f"deauthorize:{access_token}")

    async def get_activity(self, token: str, aid: int) -> dict | None:
        self.calls.append(f"activity:{aid}:{token}")
        a = self.activities.get(aid)
        return dict(a[0]) if a else None

    async def get_streams(self, token: str, aid: int) -> dict:
        self.calls.append(f"streams:{aid}")
        act, fixes = self.activities[aid]
        t0 = fixes[0]["t"]
        return {"latlng": [[f["lat"], f["lng"]] for f in fixes], "time": [(f["t"] - t0) // 1000 for f in fixes]}

    async def list_activities(self, token: str, after_s: int, per_page: int) -> list[dict]:
        self.calls.append("list")
        return [a for a, _ in self.activities.values()][:per_page]


@pytest.fixture
def strava():
    fake = FakeStrava()
    set_strava_client(lambda s: fake)
    yield fake
    set_strava_client(None)


@pytest.fixture
def app_(make_app):
    return make_app(**STRAVA)


def connect(client, h, strava) -> None:
    r = client.post("/v1/strava/connect", headers=hdr(h))
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["authorize_url"])
    q = parse_qs(url.query)
    assert url.netloc == "www.strava.com" and url.path == "/oauth/mobile/authorize"
    assert q["redirect_uri"] == ["https://looprun.example/v1/strava/callback"]
    assert q["client_id"] == ["12345"] and "activity:read_all" in q["scope"][0]
    page = client.get(
        "/v1/strava/callback", params={"state": q["state"][0], "code": "the-code", "scope": "read,activity:read_all"}
    )
    assert page.status_code == 200, page.text
    assert "Strava is connected" in page.text


def event(client, aspect: str, aid: int, owner: int = ATHLETE, updates=None, t: int = 1, otype="activity"):
    body = {
        "object_type": otype,
        "object_id": aid,
        "aspect_type": aspect,
        "owner_id": owner,
        "subscription_id": 1,
        "event_time": t,
        "updates": updates or {},
    }
    r = client.post("/v1/strava/webhook", json=body)
    assert r.status_code == 200, r.text
    return r


def strava_runs(client) -> list[dict]:
    return db_run(client, lambda db: db.runs.find({"source": "strava"}).to_list(None))


# ---------------------------------------------------------------- setup and connect
def test_not_set_up_means_not_available(client):
    a = login(client, "alice")
    assert client.get("/v1/strava", headers=hdr(a)).json() == {"available": False, "connected": False}
    assert client.post("/v1/strava/connect", headers=hdr(a)).status_code == 503


def test_connect_stores_tokens_and_imports_recent_runs(app_, strava):
    a = login(app_, "alice")
    strava.add_run(11, square_fixes(t0=T0 - 3_600_000))
    connect(app_, a, strava)
    st = app_.get("/v1/strava", headers=hdr(a)).json()
    assert st["connected"] and st["available"] and st["athlete_name"] == "Vivek M."
    assert st["imported_runs"] == 1 and st["claims_territory"] is True
    conn = db_run(app_, lambda db: db.strava_connections.find_one({}))
    assert conn["athlete_id"] == ATHLETE and conn["refresh_token"] == "ref-1"
    [run] = strava_runs(app_)
    assert run["_id"] == run_id_for(11) and run["status"] == "accepted" and run["cells_claimed"] > 0
    assert run["visibility"] == "private" and run["title"] == "Morning Run"
    assert run["route"], "the route is kept so the owner sees it on their run"
    # the cells are on the map like those of a run recorded in the app
    assert any(c["mine"] for c in cells_of(app_, a))


def test_the_state_is_single_use_and_a_refusal_stores_nothing(app_, strava):
    a = login(app_, "alice")
    r = app_.post("/v1/strava/connect", headers=hdr(a))
    state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
    page = app_.get("/v1/strava/callback", params={"state": state, "error": "access_denied"})
    assert "not connected" in page.text
    again = app_.get("/v1/strava/callback", params={"state": state, "code": "c", "scope": "activity:read"})
    assert again.status_code == 400 and "expired" in again.text
    assert app_.get("/v1/strava", headers=hdr(a)).json()["connected"] is False


def test_without_the_activity_scope_nothing_is_connected(app_, strava):
    a = login(app_, "alice")
    r = app_.post("/v1/strava/connect", headers=hdr(a))
    state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
    page = app_.get("/v1/strava/callback", params={"state": state, "code": "c", "scope": "read"})
    assert "needs to see your activities" in page.text
    assert not any(c.startswith("exchange") for c in strava.calls)


def test_one_strava_account_belongs_to_one_looprun_account(app_, strava):
    a, b = login(app_, "alice"), login(app_, "bob")
    connect(app_, a, strava)
    r = app_.post("/v1/strava/connect", headers=hdr(b))
    state = parse_qs(urlparse(r.json()["authorize_url"]).query)["state"][0]
    page = app_.get("/v1/strava/callback", params={"state": state, "code": "c", "scope": "activity:read_all"})
    assert page.status_code == 409


# ---------------------------------------------------------------- webhook
def test_webhook_check_echoes_the_challenge_only_with_the_right_token(app_):
    good = verify_token(app_.app.state.res.settings)
    q = {"hub.mode": "subscribe", "hub.challenge": "abc123", "hub.verify_token": good}
    r = app_.get("/v1/strava/webhook", params=q)
    assert r.status_code == 200 and r.json() == {"hub.challenge": "abc123"}
    assert app_.get("/v1/strava/webhook", params={**q, "hub.verify_token": "nope"}).status_code == 403


def test_a_new_strava_run_is_imported_once_and_private_to_its_owner(app_, strava):
    a, b = login(app_, "alice"), login(app_, "bob")
    connect(app_, a, strava)
    strava.add_run(21, square_fixes(t0=T0 - 600_000))
    event(app_, "create", 21)
    event(app_, "create", 21)  # Strava's retry of the same event
    event(app_, "create", 21, t=2)  # a second event for the same activity
    assert len(strava_runs(app_)) == 1
    rid = run_id_for(21)
    own = app_.get("/v1/runs", headers=hdr(a)).json()["items"]
    assert own[0]["id"] == rid and own[0]["source"] == "strava" and own[0]["visibility"] == "private"
    route = app_.get(f"/v1/runs/{rid}/route", headers=hdr(a))
    assert route.status_code == 200 and len(route.json()["points"]) >= 4
    # nobody else sees the run, its route or its card, even a follower
    app_.put(f"/v1/users/{a['_uid']}/follow", headers=hdr(b))
    assert app_.get(f"/v1/runs/{rid}/route", headers=hdr(b)).status_code == 404
    assert all(c["id"] != rid for c in app_.get("/v1/feed", headers=hdr(b)).json()["items"])
    # and the owner cannot make it public or share the route
    for body in ({"visibility": "public"}, {"visibility": "followers"}, {"route_shared": True}):
        r = app_.patch(f"/v1/runs/{rid}", json=body, headers=hdr(a))
        assert r.status_code == 422 and r.json()["detail"]["code"] == "strava_private"
    assert app_.patch(f"/v1/runs/{rid}", json={"title": "Lake loop"}, headers=hdr(a)).status_code == 200


def test_rides_manual_and_unknown_athletes_are_skipped(app_, strava):
    a = login(app_, "alice")
    connect(app_, a, strava)
    strava.add_run(31, square_fixes(t0=T0 - 900_000), sport="Ride")
    strava.add_run(32, square_fixes(t0=T0 - 800_000), manual=True)
    event(app_, "create", 31)
    event(app_, "create", 32)
    event(app_, "create", 33, owner=999)
    assert strava_runs(app_) == []
    assert "activity:33:acc-1" not in strava.calls


def test_a_run_recorded_in_the_app_is_not_imported_twice(app_, strava):
    a = login(app_, "alice")
    connect(app_, a, strava)
    fixes = square_fixes(t0=T0 - 1_200_000)
    upload(app_, a, fixes)
    strava.add_run(41, fixes)
    event(app_, "create", 41)
    assert strava_runs(app_) == []
    m = db_run(app_, lambda db: db.strava_activities.find_one({"_id": 41}))
    assert m["status"] == "duplicate"


def test_title_type_and_delete_updates(app_, strava):
    a = login(app_, "alice")
    connect(app_, a, strava)
    strava.add_run(51, square_fixes(t0=T0 - 600_000))
    event(app_, "create", 51)
    event(app_, "update", 51, updates={"title": "Sunset 5k"})
    assert strava_runs(app_)[0]["title"] == "Sunset 5k"
    event(app_, "update", 51, updates={"type": "Ride"}, t=3)
    assert strava_runs(app_) == []
    strava.add_run(52, square_fixes(t0=T0 - 300_000))
    event(app_, "create", 52)
    assert len(strava_runs(app_)) == 1
    event(app_, "delete", 52)
    assert strava_runs(app_) == []
    assert app_.get("/v1/strava", headers=hdr(a)).json()["imported_runs"] == 0


def test_with_claims_off_the_run_and_route_are_kept_but_no_cells(make_app, strava):
    c = make_app(**STRAVA, strava_claims=False)
    a = login(c, "alice")
    connect(c, a, strava)
    strava.add_run(61, square_fixes(t0=T0 - 600_000))
    event(c, "create", 61)
    [run] = strava_runs(c)
    assert run["status"] == "accepted" and run["cells_claimed"] == 0 and run["route"]
    assert not any(x["mine"] for x in cells_of(c, a))
    assert c.get("/v1/strava", headers=hdr(a)).json()["claims_territory"] is False


def test_expired_tokens_are_refreshed(app_, strava):
    a = login(app_, "alice")
    strava.expires_at = T0 // 1000 + 60  # about to expire
    connect(app_, a, strava)
    strava.expires_at = T0 // 1000 + 6 * 3600
    strava.add_run(71, square_fixes(t0=T0 - 600_000))
    event(app_, "create", 71)
    assert "refresh:ref-1" in strava.calls and "activity:71:acc-2" in strava.calls
    conn = db_run(app_, lambda db: db.strava_connections.find_one({}))
    assert conn["refresh_token"] == "ref-2"


def test_a_refused_refresh_asks_the_user_to_reconnect(app_, strava):
    a = login(app_, "alice")
    strava.expires_at = T0 // 1000 + 60
    connect(app_, a, strava)
    strava.refresh_fails = True
    strava.add_run(72, square_fixes(t0=T0 - 600_000))
    event(app_, "create", 72)
    assert strava_runs(app_) == []
    assert app_.get("/v1/strava", headers=hdr(a)).json()["needs_reconnect"] is True


def test_disconnect_and_deauthorization_remove_imported_runs(app_, strava):
    a = login(app_, "alice")
    connect(app_, a, strava)
    strava.add_run(81, square_fixes(t0=T0 - 600_000))
    event(app_, "create", 81)
    r = app_.delete("/v1/strava", headers=hdr(a))
    assert r.json() == {"connected": False, "removed_runs": 1}
    assert "deauthorize:acc-1" in strava.calls and strava_runs(app_) == []
    # connect again, then the athlete revokes LoopRun in Strava's settings
    connect(app_, a, strava)
    event(app_, "create", 81, t=9)
    assert len(strava_runs(app_)) == 1
    event(app_, "update", ATHLETE, otype="athlete", updates={"authorized": "false"}, t=10)
    assert strava_runs(app_) == [] and app_.get("/v1/strava", headers=hdr(a)).json()["connected"] is False


def test_account_deletion_removes_the_strava_connection(app_, strava):
    a = login(app_, "alice")
    connect(app_, a, strava)
    assert app_.delete("/v1/me", headers=hdr(a)).status_code == 204
    assert db_run(app_, lambda db: db.strava_connections.count_documents({})) == 0


def test_bad_webhook_bodies_are_refused(app_):
    assert app_.post("/v1/strava/webhook", json={"object_type": "activity"}).status_code == 400
    assert app_.post("/v1/strava/webhook", json=[1, 2]).status_code == 400
