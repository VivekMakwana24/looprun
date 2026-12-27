"""process_run and effort_credit."""

from __future__ import annotations

from dataclasses import replace

from .clean import clean_fixes
from .flags import cumulative_distance, speed_flags
from .loops import find_loops
from .models import Config, Fix, Flag, RunResult

MIN_FIXES = 20
IMPLAUSIBLE_AREA_KM2 = 5.0
IMPLAUSIBLE_EDGE_M = 2000.0
MOVING_SPEED_MS = 0.5
# Distance and moving time use fixes up to this accuracy, like the app's on-screen distance.
# Loops, cells and the speed checks keep the stricter Config.max_acc_m. Under trees or between
# buildings a phone often reports 30-50 m; dropping those left whole runs at 0 km.
DISTANCE_MAX_ACC_M = 50.0


def route_distance(fixes: list[Fix], cfg: Config = Config()) -> tuple[float, int]:
    """Distance (m) and moving time (s) of a run, from every fix good enough to follow the route.

    A hop faster than cfg.max_jump_speed_ms is a GPS glitch: it is skipped (not counted) and the
    next fix is measured from the last good one. After several glitches in a row the GPS has moved
    on, and the new place becomes the reference without counting the jump. Same rule as the app's
    recorder.
    """
    usable = clean_fixes(fixes, replace(cfg, max_acc_m=max(cfg.max_acc_m, DISTANCE_MAX_ACC_M)))
    distance = moving = 0.0
    rejected = 0
    last: Fix | None = None
    for f in usable:
        if last is None:
            last = f
            continue
        hop = cumulative_distance([last, f])[-1]
        dt = (f.t - last.t) / 1000
        if hop / dt > cfg.max_jump_speed_ms and rejected < 5:
            rejected += 1
            continue
        if hop / dt <= cfg.max_jump_speed_ms:
            distance += hop
            if hop / dt > MOVING_SPEED_MS:
                moving += dt
        rejected = 0
        last = f
    return distance, int(round(moving))


def process_run(fixes: list[Fix], cfg: Config = Config()) -> RunResult:
    flags: list[Flag] = []

    mock = sum(1 for f in fixes if f.mock)
    if mock:
        flags.append(Flag("mock_location", "hard", f"{mock} of {len(fixes)} fixes are mock"))

    cleaned = clean_fixes(fixes, cfg)
    if len(cleaned) < MIN_FIXES:
        flags.append(Flag("too_few_fixes", "soft",
                          f"{len(cleaned)} usable fixes, need {MIN_FIXES}"))

    cum = cumulative_distance(cleaned)
    distance_m, moving = route_distance(fixes, cfg)
    flags.extend(speed_flags(cleaned, cum, cfg))

    loops, loop_flags = find_loops(cleaned, cfg)
    flags.extend(loop_flags)
    if loops:
        longest = max((cum[i] - cum[i - 1] for i in range(1, len(cum))), default=0.0)
        big = max(lp.area_km2 for lp in loops)
        if big > IMPLAUSIBLE_AREA_KM2 or longest > IMPLAUSIBLE_EDGE_M:
            flags.append(Flag("implausible_loop", "soft",
                              f"largest loop {big:.2f} km2, longest edge {longest:.0f} m"))

    hard = any(f.severity == "hard" for f in flags)
    cells = [] if hard else sorted({c for lp in loops for c in lp.cells})
    return RunResult(
        distance_m=distance_m,
        moving_seconds=moving,
        loops=loops,
        flags=flags,
        cells=cells,
    )


def effort_credit(moving_seconds: int, n_cells: int, cfg: Config = Config()) -> float:
    if n_cells <= 0:
        return 0.0
    minutes = max(0.0, moving_seconds / 60)
    return min(minutes, cfg.effort_cap_minutes) / n_cells
