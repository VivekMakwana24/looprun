"""Design v2 (docs/design/README.md WP3 and WP4): run titles, visibility, the Discover wall, card shapes and shared
routes. Nothing here may reveal a position that the phase 1a rules hide."""

from __future__ import annotations

import h3

from app import runview

from .conftest import T0, login
from .phase1a import K1, find, follow, get, patch, put, seed_run, uid, upd

CENTRE = h3.latlng_to_cell(50.0, 8.7, 10)
RING = sorted(h3.grid_disk(CENTRE, 1))
LINE = [[50.0, 8.7 + i * 0.0005] for i in range(60)]  # about 2.1 km due east


def ids(resp):
    assert resp.status_code == 200, resp.text
    return [c["id"] for c in resp.json()["items"]]


# ---------------------------------------------------------------- PATCH /runs/{id}
def test_owner_names_the_run_and_others_cannot(client):
    a, b = login(client, "alice"), login(client, "bob")
    rid = seed_run(client, a, at=T0 - 5)
    r = patch(client, a, f"/runs/{rid}", {"title": "  Canal   loop ", "description": "Windy.\nGood legs."})
    assert r.status_code == 200 and r.json()["title"] == "Canal loop"
    assert r.json()["description"] == "Windy.\nGood legs."
    assert patch(client, b, f"/runs/{rid}", {"title": "mine now"}).status_code == 404
    assert patch(client, a, f"/runs/{rid}", {"title": "x" * 61}).json()["detail"]["code"] == "bad_text"
    assert patch(client, a, f"/runs/{rid}", {"description": "y" * 201}).status_code == 422
    assert patch(client, a, f"/runs/{rid}", {"title": "a\u0007b"}).status_code == 422
    assert patch(client, a, f"/runs/{rid}", {"title": ""}).json()["title"] is None  # empty clears it
    assert find(client, "runs", {"_id": rid})[0]["description"] == "Windy.\nGood legs."  # untouched field kept


def test_a_bad_word_in_a_title_is_refused(make_app, tmp_path):
    words = tmp_path / "words.txt"
    words.write_text("badword\n")
    c = make_app(profanity_list_path=str(words), **K1)
    a = login(c, "alice")
    rid = seed_run(c, a, at=T0 - 5)
    assert patch(c, a, f"/runs/{rid}", {"title": "a badword run"}).json()["detail"]["code"] == "text_rejected"
    assert patch(c, a, f"/runs/{rid}", {"title": "a good run"}).status_code == 200


# ---------------------------------------------------------------- visibility
def test_a_private_run_is_seen_by_its_owner_only(client):
    a, b = login(client, "alice"), login(client, "bob")
    follow(client, a, b)
    rid = seed_run(client, b, at=T0 - 5)
    assert ids(get(client, a, "/feed")) == [rid]
    assert patch(client, b, f"/runs/{rid}", {"visibility": "private"}).json()["visibility"] == "private"
    assert ids(get(client, a, "/feed")) == [] and ids(get(client, a, "/feed/discover")) == []
    assert put(client, a, f"/runs/{rid}/kudos").status_code == 404
    assert get(client, a, f"/runs/{rid}/comments").status_code == 404
    assert ids(get(client, b, "/feed")) == [rid] and ids(get(client, b, "/runs")) == [rid]


def test_making_a_private_run_visible_again_restarts_the_publish_delay(make_app, clock):
    c = make_app(publish_delay_seconds=1800, **K1)
    a, b = login(c, "alice"), login(c, "bob")
    follow(c, a, b)
    rid = seed_run(c, b, at=clock.now - 86_400_000, visibility="private")
    assert ids(get(c, a, "/feed")) == []
    patch(c, b, f"/runs/{rid}", {"visibility": "followers"})
    assert ids(get(c, a, "/feed")) == []  # not at once: the delay counts from now
    clock.advance(seconds=1800)
    assert ids(get(c, a, "/feed")) == [rid]


def test_discover_adds_public_runs_of_strangers_but_never_followers_only_ones(client):
    a, b, s = login(client, "alice"), login(client, "bob"), login(client, "stranger")
    follow(client, a, b)
    mine = seed_run(client, a, at=T0 - 1)
    friend = seed_run(client, b, at=T0 - 2)
    shy = seed_run(client, s, at=T0 - 3)
    loud = seed_run(client, s, at=T0 - 4, visibility="public")
    assert ids(get(client, a, "/feed/discover")) == [mine, friend, loud]
    assert ids(get(client, a, "/feed")) == [mine, friend]  # the feed itself does not change
    assert shy not in ids(get(client, a, "/feed/discover"))
    assert put(client, a, f"/runs/{loud}/kudos").status_code == 200  # a public card can be cheered
    put(client, s, f"/users/{uid(a)}/block")
    assert ids(get(client, a, "/feed/discover")) == [mine, friend]  # blocks win over public
    upd(client, "users", {"_id": uid(s)}, {"$set": {"deleting": True}})
    assert loud not in ids(get(client, b, "/feed/discover"))


def test_discover_pages_with_a_cursor(client):
    a = login(client, "alice")
    runs = [seed_run(client, a, at=T0 - i) for i in range(5)]
    first = get(client, a, "/feed/discover", limit=2).json()
    second = get(client, a, "/feed/discover", limit=2, cursor=first["next_cursor"]).json()
    third = get(client, a, "/feed/discover", limit=2, cursor=second["next_cursor"]).json()
    got = [c["id"] for p in (first, second, third) for c in p["items"]]
    assert got == runs and third["next_cursor"] is None


# ---------------------------------------------------------------- shape
def test_the_shape_is_relative_offsets_without_home_zone_cells_for_others(client):
    a, b = login(client, "alice"), login(client, "bob")
    follow(client, a, b)
    seed_run(client, b, at=T0 - 5, claimed=tuple(RING))
    shape = get(client, a, "/feed").json()["items"][0]["shape"]
    assert len(shape) == 7 and min(q for q, _ in shape) == 0 and min(r for _, r in shape) == 0
    assert sorted(map(tuple, shape)) == sorted({(q, r) for q, r in shape})  # seven different hexagons
    upd(client, "users", {"_id": uid(b)}, {"$set": {"home_zones": [{"lat": 50.0, "lng": 8.7, "radius_m": 400}]}})
    assert get(client, a, "/feed").json()["items"][0]["shape"] == []
    assert len(get(client, b, "/feed").json()["items"][0]["shape"]) == 7  # the owner still sees their own


def test_the_shape_is_capped_and_neighbours_are_one_step_apart():
    disk = sorted(h3.grid_disk(CENTRE, 4))  # 61 cells
    shape = runview.shape_of(disk)
    assert len(shape) == runview.SHAPE_MAX_CELLS
    pair = runview.shape_of([CENTRE, h3.grid_ring(CENTRE, 1)[0]])
    (q0, r0), (q1, r1) = pair
    dq, dr = q1 - q0, r1 - r0
    assert (abs(dq) + abs(dr) + abs(dq + dr)) // 2 == 1  # axial distance 1


# ---------------------------------------------------------------- route
def test_the_route_is_served_only_when_shared_and_trimmed(client):
    a, b, s = login(client, "alice"), login(client, "bob"), login(client, "stranger")
    follow(client, a, b)
    rid = seed_run(client, b, at=T0 - 5, route=LINE)
    assert get(client, a, f"/runs/{rid}/route").status_code == 404  # not shared yet
    card = patch(client, b, f"/runs/{rid}", {"route_shared": True}).json()
    assert card["route_shared"] is True
    pts = get(client, a, f"/runs/{rid}/route").json()["points"]
    assert pts[0][1] > LINE[0][1] + 0.0025 and pts[-1][1] < LINE[-1][1] - 0.0025  # 200 m off each end (~0.0028)
    assert get(client, s, f"/runs/{rid}/route").status_code == 404  # not a follower, run not public
    patch(client, b, f"/runs/{rid}", {"visibility": "private"})
    assert get(client, a, f"/runs/{rid}/route").status_code == 404


def test_the_route_skips_home_zones():
    zone = (50.0, 8.7 + 30 * 0.0005, 150.0)  # around the middle of the line
    pts = runview.shared_route(LINE, [zone])
    assert pts and all(runview._metres((p[0], p[1]), zone[:2]) > zone[2] for p in pts)
    assert runview.shared_route(LINE[:5], []) == []  # shorter than the two trimmed ends: nothing


def test_processing_keeps_a_simplified_route_only_for_accepted_runs():
    fixes = [[50.0, 8.7 + i * 0.0001, i * 1000, 5.0, False] for i in range(200)]
    route = runview.route_from_fixes(fixes)
    assert len(route) == 2  # a straight line simplifies to its ends
    noisy = fixes + [[50.0, 8.72, 201_000, 500.0, False], [50.001, 8.72, 202_000, 5.0, True]]
    assert runview.route_from_fixes(noisy) == route  # bad accuracy and mock fixes are left out
