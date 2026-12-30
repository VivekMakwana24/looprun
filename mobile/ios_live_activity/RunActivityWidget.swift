// The RunActivity widget extension: draws a run that Looprun is recording on the lock screen and in the
// Dynamic Island. tool/patch_ios_live_activity.py copies this folder to ios/RunActivity, together with
// RunActivityAttributes.swift from packages/looprun_live_activity, and adds the extension target.

import ActivityKit
import SwiftUI
import WidgetKit

@main
struct RunActivityBundle: WidgetBundle {
    var body: some Widget {
        RunActivityWidget()
    }
}

/// Looprun's lime accent (the night theme).
private let accent = Color(red: 0xC8 / 255, green: 0xF5 / 255, blue: 0x60 / 255)

struct RunActivityWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: RunActivityAttributes.self) { context in
            LockScreenRunView(state: context.state)
                .activityBackgroundTint(Color.black.opacity(0.82))
                .activitySystemActionForegroundColor(accent)
        } dynamicIsland: { context in
            let state = context.state
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Figure(value: state.distance, label: state.unit, alignment: .leading)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    VStack(alignment: .trailing, spacing: 2) {
                        RunClock(state: state)
                            .font(.system(size: 26, weight: .semibold).monospacedDigit())
                            .multilineTextAlignment(.trailing)
                        Text("time").font(.caption2).foregroundColor(.secondary)
                    }
                }
                DynamicIslandExpandedRegion(.bottom) {
                    HStack {
                        Text("Pace \(state.pace) /km").font(.footnote.monospacedDigit())
                        Spacer()
                        if !state.note.isEmpty {
                            Text(state.note).font(.footnote).foregroundColor(accent)
                        }
                    }
                }
            } compactLeading: {
                HStack(spacing: 3) {
                    Image(systemName: state.paused ? "pause.fill" : "figure.run")
                        .foregroundColor(accent)
                    Text("\(state.distance) \(state.unit)").font(.caption.monospacedDigit())
                }
            } compactTrailing: {
                RunClock(state: state)
                    .font(.caption.monospacedDigit())
                    .frame(maxWidth: 52)
                    .multilineTextAlignment(.trailing)
            } minimal: {
                Image(systemName: state.paused ? "pause.fill" : "figure.run")
                    .foregroundColor(accent)
            }
            .keylineTint(accent)
        }
    }
}

/// The run's time. While running iOS ticks it on its own from `timerStart`; while paused it stands still.
struct RunClock: View {
    let state: RunActivityAttributes.ContentState

    var body: some View {
        if state.paused {
            Text(state.elapsed)
        } else {
            Text(state.timerStart, style: .timer)
        }
    }
}

struct Figure: View {
    let value: String
    let label: String
    var alignment: HorizontalAlignment = .center

    var body: some View {
        VStack(alignment: alignment, spacing: 2) {
            Text(value).font(.system(size: 26, weight: .semibold).monospacedDigit())
            Text(label).font(.caption2).foregroundColor(.secondary)
        }
    }
}

struct LockScreenRunView: View {
    let state: RunActivityAttributes.ContentState

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Image(systemName: state.paused ? "pause.fill" : "figure.run")
                Text(state.paused ? "PAUSED" : "LOOPRUN")
                    .font(.caption.weight(.bold))
                    .tracking(1)
                Spacer()
                if !state.note.isEmpty && !state.paused {
                    Text(state.note).font(.caption)
                }
            }
            .foregroundColor(accent)
            HStack(alignment: .bottom) {
                Figure(value: state.distance, label: state.unit, alignment: .leading)
                Spacer()
                VStack(spacing: 2) {
                    RunClock(state: state)
                        .font(.system(size: 26, weight: .semibold).monospacedDigit())
                        .multilineTextAlignment(.center)
                    Text("time").font(.caption2).foregroundColor(.secondary)
                }
                Spacer()
                Figure(value: state.pace, label: "/km", alignment: .trailing)
            }
        }
        .foregroundColor(.white)
        .padding(16)
    }
}
