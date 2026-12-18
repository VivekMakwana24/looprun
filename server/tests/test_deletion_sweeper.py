"""An interrupted DELETE /me that the owner never repeats is finished by the deletion sweeper (celery beat)."""

from __future__ import annotations

import asyncio

from app import processing

from .conftest import db_run, hdr, login, run_loop
from .test_hardening import res_of
from .test_hardening2 import K1, hold_user_lock, release_user_lock


def user_doc(c, uid):
    return db_run(c, lambda db: db.users.find_one({"_id": uid}))


def interrupted_delete(c, a):
    """DELETE /me hits a busy lock, answers 503 and leaves the account in `deleting`."""
    hold_user_lock(c, a["_uid"])
    assert c.delete("/v1/me", headers=hdr(a)).status_code == 503
    release_user_lock(c, a["_uid"])


def test_interrupted_deletion_is_finished_after_an_hour(make_app, clock):
    c = make_app(**K1)
    a = login(c, "a")
    run_loop(c, a)
    interrupted_delete(c, a)
    first = user_doc(c, a["_uid"])
    assert first["deleting"] is True and first["deleting_since"] == clock()

    clock.advance(seconds=600)
    assert asyncio.run(processing.sweep_stuck_deletions(res_of(c))) == 0  # too young: the app may still retry
    assert user_doc(c, a["_uid"]) is not None

    clock.advance(seconds=3001)
    assert asyncio.run(processing.sweep_stuck_deletions(res_of(c))) == 1
    assert user_doc(c, a["_uid"]) is None
    assert db_run(c, lambda db: db.runs.count_documents({"user_id": a["_uid"]})) == 0
    assert db_run(c, lambda db: db.cell_power.count_documents({"user_id": a["_uid"]})) == 0


def test_a_repeated_attempt_keeps_the_first_deleting_since(make_app, clock):
    c = make_app(**K1)
    a = login(c, "a")
    interrupted_delete(c, a)
    first = user_doc(c, a["_uid"])["deleting_since"]
    clock.advance(seconds=120)
    interrupted_delete(c, a)
    assert user_doc(c, a["_uid"])["deleting_since"] == first


def test_accounts_marked_before_the_timestamp_existed_are_swept(make_app):
    c = make_app(**K1)
    a = login(c, "a")
    db_run(c, lambda db: db.users.update_one({"_id": a["_uid"]}, {"$set": {"deleting": True}}))
    assert asyncio.run(processing.sweep_stuck_deletions(res_of(c))) == 1
    assert user_doc(c, a["_uid"]) is None


def test_the_sweeper_leaves_normal_accounts_alone_and_survives_a_failure(make_app, clock, monkeypatch):
    c = make_app(**K1)
    a, b, keep = login(c, "a"), login(c, "b"), login(c, "keep")
    interrupted_delete(c, a)
    interrupted_delete(c, b)
    clock.advance(seconds=3601)
    real = processing.delete_account

    async def flaky(res, uid):
        if uid == a["_uid"]:
            raise ConnectionError("mongo hiccup")
        await real(res, uid)

    monkeypatch.setattr(processing, "delete_account", flaky)
    assert asyncio.run(processing.sweep_stuck_deletions(res_of(c))) == 1
    assert user_doc(c, b["_uid"]) is None
    assert user_doc(c, a["_uid"])["deleting"] is True  # left for the next sweep
    assert user_doc(c, keep["_uid"]) is not None
    monkeypatch.undo()
    assert asyncio.run(processing.sweep_stuck_deletions(res_of(c))) == 1
    assert user_doc(c, a["_uid"]) is None


def test_deletion_sweeper_task_is_scheduled(make_app, clock):
    from app.worker import celery_app, sweep_stuck_deletions_task

    c = make_app(**K1)
    a = login(c, "a")
    interrupted_delete(c, a)
    clock.advance(seconds=3601)
    assert sweep_stuck_deletions_task() == 1
    assert user_doc(c, a["_uid"]) is None
    entry = celery_app.conf.beat_schedule["sweep-stuck-deletions"]
    assert entry["task"] == "looprun.sweep_stuck_deletions" and entry["schedule"] == 900.0
