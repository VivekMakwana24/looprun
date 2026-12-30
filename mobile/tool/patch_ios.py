#!/usr/bin/env python3
"""Adds what Looprun needs to the generated ios/Runner/Info.plist. Safe to run repeatedly.

- UIBackgroundModes contains "location": without it iOS suspends the app when the screen locks and a run
  gets no GPS points until the phone is unlocked (geolocator quietly leaves background updates off).
- The location usage texts iOS shows in its permission prompt (kept if they are already set).
- NSSupportsLiveActivities: lets the app show the run on the lock screen as a Live Activity (the widget
  extension itself is added by tool/patch_ios_live_activity.py).

Everything else in the file (GIDClientID, URL schemes, your own edits) is left as it is.
Usage: python3 tool/patch_ios.py [path/to/Info.plist]
"""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path

WHEN_IN_USE = (
    "Looprun uses your location while you record a run, to measure your distance and the loops you close. "
    "Recording keeps going while the screen is locked."
)
ALWAYS = (
    "Looprun only uses your location while you record a run, including while the screen is locked. "
    "It never tracks you in the background otherwise."
)


def patch(data: dict) -> list[str]:
    changed: list[str] = []
    modes = list(data.get("UIBackgroundModes", []))
    if "location" not in modes:
        modes.append("location")
        data["UIBackgroundModes"] = modes
        changed.append("UIBackgroundModes += location")
    if data.get("NSSupportsLiveActivities") is not True:
        data["NSSupportsLiveActivities"] = True
        changed.append("NSSupportsLiveActivities")
    for key, text in (
        ("NSLocationWhenInUseUsageDescription", WHEN_IN_USE),
        ("NSLocationAlwaysAndWhenInUseUsageDescription", ALWAYS),
    ):
        if not data.get(key):
            data[key] = text
            changed.append(key)
    return changed


def main() -> int:
    here = Path(__file__).resolve().parent.parent
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "ios" / "Runner" / "Info.plist"
    if not path.exists():
        print(f"patch_ios: {path} not found (run tool/bootstrap.sh first)", file=sys.stderr)
        return 1
    with path.open("rb") as f:
        data = plistlib.load(f)
    changed = patch(data)
    if changed:
        with path.open("wb") as f:
            plistlib.dump(data, f)
        print("patch_ios: " + ", ".join(changed))
    else:
        print("patch_ios: Info.plist already set up")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
