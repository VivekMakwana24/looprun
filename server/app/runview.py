"""Design v2 additions to what others may see of a run (docs/design/README.md, WP3 and WP4).

- `shape`: the claimed cells as relative axial offsets, so the app can draw the hexagon cluster without learning
  where it is (no lat, lng or cell ids; home-zone cells removed for anybody but the owner).
- the shared route: a simplified line kept on accepted runs, served only when the owner opts in, with the first and
  last 200 m trimmed and every point inside one of the owner's home zones dropped at serve time.
"""

from __future__ import annotations

import math
from typing import Any

import h3

SHAPE_MAX_CELLS = 40
ROUTE_SIMPLIFY_M = 25.0
ROUTE_TRIM_M = 200.0
ROUTE_MAX_POINTS = 2000
TITLE_MAX = 60
DESCRIPTION_MAX = 200
VISIBILITIES = ("private", "followers", "public")
EARTH_M = 6_371_000.0


# ---------------------------------------------------------------- shape
def shape_of(cells: list[str]) -> list[list[int]]:
    """Axial offsets [[q, r], ...] of at most SHAPE_MAX_CELLS cells, relative to the first one and shifted so the
    smallest q and r are 0. H3's local IJ axes are 120 degrees apart; axial (60 degrees) is (i - j, j). Cells that
    cannot be placed relative to the first (other face, pentagon) are left out."""
    if not cells:
        return []
    origin = cells[0]
    pts: list[tuple[int, int]] = []
    for c in cells[:SHAPE_MAX_CELLS]:
        try:
            i, j = h3.cell_to_local_ij(origin, c)
        except Exception:  # noqa: BLE001 - h3 raises several error types for unplaceable cells or bad ids
            continue
        pts.append((i - j, j))
    if not pts:
        return []
    mq, mr = min(p[0] for p in pts), min(p[1] for p in pts)
    return [[q - mq, r - mr] for q, r in pts]


# ---------------------------------------------------------------- route
def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH_M * math.asin(min(1.0, math.sqrt(h)))


def _offset_m(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distance of p from the segment a-b, on a local flat projection (fine at running scale)."""
    k = math.cos(math.radians(a[0]))
    ax, ay = 0.0, 0.0
    bx, by = (b[1] - a[1]) * k, b[0] - a[0]
    px, py = (p[1] - a[1]) * k, p[0] - a[0]
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        t = 0.0
    else:
        t = max(0.0, min(1.0, (px * dx + py * dy) / (dx * dx + dy * dy)))
    cx, cy = ax + t * dx, ay + t * dy
    return math.hypot(px - cx, py - cy) * (math.pi / 180) * EARTH_M


def simplify(points: list[tuple[float, float]], tolerance_m: float = ROUTE_SIMPLIFY_M) -> list[tuple[float, float]]:
    """Douglas-Peucker, iterative (long runs would overflow recursion)."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        s, e = stack.pop()
        best, idx = 0.0, -1
        for i in range(s + 1, e):
            d = _offset_m(points[i], points[s], points[e])
            if d > best:
                best, idx = d, i
        if idx >= 0 and best > tolerance_m:
            keep[idx] = True
            stack.append((s, idx))
            stack.append((idx, e))
    return [p for p, k in zip(points, keep, strict=True) if k]


ROUTE_MAX_ACC_M = 50.0


def route_from_fixes(fixes: list[Any]) -> list[list[float]]:
    """The line stored on an accepted run: stored fixes are [lat, lng, t, acc, mock]; real fixes with a usable
    accuracy, simplified, capped."""
    pts = [(float(f[0]), float(f[1])) for f in fixes if not f[4] and f[3] <= ROUTE_MAX_ACC_M]
    line = simplify(pts)
    if len(line) > ROUTE_MAX_POINTS:
        step = math.ceil(len(line) / ROUTE_MAX_POINTS)
        line = line[::step] + [line[-1]]
    return [[round(a, 6), round(b, 6)] for a, b in line]


def _trim_start(points: list[tuple[float, float]], metres: float) -> list[tuple[float, float]]:
    """Drop the first `metres` of the line, cutting the segment where the distance runs out."""
    walked = 0.0
    for i in range(1, len(points)):
        seg = _metres(points[i - 1], points[i])
        if walked + seg >= metres:
            f = (metres - walked) / seg if seg else 0.0
            a, b = points[i - 1], points[i]
            cut = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            return [cut, *points[i:]]
        walked += seg
    return []


def shared_route(route: list[list[float]], zones: list[tuple[float, float, float]]) -> list[list[float]]:
    """What a viewer gets: first and last ROUTE_TRIM_M removed, points inside any home zone dropped (the line is cut
    there, so a single line may come back with a gap closed straight across; fine for a picture)."""
    pts = [(p[0], p[1]) for p in route]
    pts = _trim_start(pts, ROUTE_TRIM_M)
    pts = list(reversed(_trim_start(list(reversed(pts)), ROUTE_TRIM_M)))
    if zones:
        pts = [p for p in pts if all(_metres(p, (z[0], z[1])) > z[2] for z in zones)]
    return [[round(a, 6), round(b, 6)] for a, b in pts] if len(pts) >= 2 else []


# ---------------------------------------------------------------- visibility
def visibility_of(run: dict) -> str:
    return run.get("visibility") or "followers"


def visible_from(run: dict) -> int:
    """When others may first see the run: processing time, or the moment it was made non-private again."""
    return max(run.get("processed_at", 0), run.get("visible_from", 0))
