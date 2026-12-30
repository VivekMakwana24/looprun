// The Live Activity of a run. This file is compiled twice: into the app (looprun_live_activity plugin)
// and into the RunActivity widget extension (copied there by tool/patch_ios_live_activity.py). ActivityKit
// matches the two by the type name and the coded fields, so keep them in this one file.

#if canImport(ActivityKit)
import ActivityKit
import Foundation

@available(iOS 16.1, *)
struct RunActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        /// "2.45" (km) or "320" (m).
        var distance: String
        /// "km" or "m".
        var unit: String
        /// Average pace "5:08" per km, or "--".
        var pace: String
        var paused: Bool
        /// The run's time, shown while paused ("12:34").
        var elapsed: String
        /// When the clock would have started had the run never paused: iOS ticks the time from here.
        var timerStart: Date
        /// "", "Paused", "Looking for GPS..." or "GPS signal lost".
        var note: String
    }
}
#endif
