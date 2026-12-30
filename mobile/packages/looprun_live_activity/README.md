# looprun_live_activity

The native half of Looprun's iPhone Live Activity: a method channel (`looprun/live_activity`, with `start`,
`update` and `end`) that starts, updates and ends an ActivityKit activity of type `RunActivityAttributes`.

The activity is drawn by the `RunActivity` widget extension, which `tool/patch_ios_live_activity.py` adds to
`ios/Runner.xcodeproj` (run by `tool/bootstrap.sh`). The extension compiles its own copy of
`RunActivityAttributes.swift`, copied from this package, so the two always match.

Needs iOS 16.2 or later; on older iPhones every call does nothing.
