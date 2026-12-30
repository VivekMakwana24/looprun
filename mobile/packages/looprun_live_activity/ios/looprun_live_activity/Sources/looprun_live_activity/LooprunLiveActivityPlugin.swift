import Flutter
import UIKit
#if canImport(ActivityKit)
import ActivityKit
#endif

/// Method channel "looprun/live_activity": start, update (both take the state as a map) and end.
/// Every call succeeds quietly when Live Activities are not available or switched off.
public class LooprunLiveActivityPlugin: NSObject, FlutterPlugin {
    public static func register(with registrar: FlutterPluginRegistrar) {
        let channel = FlutterMethodChannel(name: "looprun/live_activity", binaryMessenger: registrar.messenger())
        registrar.addMethodCallDelegate(LooprunLiveActivityPlugin(), channel: channel)
    }

    public func handle(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
        #if canImport(ActivityKit)
        if #available(iOS 16.2, *) {
            let args = call.arguments as? [String: Any] ?? [:]
            switch call.method {
            case "start":
                RunActivityController.shared.start(args, done: result)
            case "update":
                RunActivityController.shared.update(args, done: result)
            case "end":
                RunActivityController.shared.end(done: result)
            default:
                result(FlutterMethodNotImplemented)
            }
            return
        }
        #endif
        result(nil)
    }
}

#if canImport(ActivityKit)
@available(iOS 16.2, *)
final class RunActivityController {
    static let shared = RunActivityController()

    private var activity: Activity<RunActivityAttributes>?

    private func state(_ args: [String: Any]) -> RunActivityAttributes.ContentState {
        let startMs = (args["timerStartMs"] as? NSNumber)?.doubleValue ?? Date().timeIntervalSince1970 * 1000
        return RunActivityAttributes.ContentState(
            distance: args["distance"] as? String ?? "0",
            unit: args["unit"] as? String ?? "m",
            pace: args["pace"] as? String ?? "--",
            paused: args["paused"] as? Bool ?? false,
            elapsed: args["elapsed"] as? String ?? "00:00",
            timerStart: Date(timeIntervalSince1970: startMs / 1000),
            note: args["note"] as? String ?? ""
        )
    }

    func start(_ args: [String: Any], done: @escaping FlutterResult) {
        let content = ActivityContent(state: state(args), staleDate: nil)
        Task {
            // A run's activity left over from a process that died is ended first.
            await self.endAll()
            guard ActivityAuthorizationInfo().areActivitiesEnabled else {
                await MainActor.run { done(false) }
                return
            }
            do {
                let started = try Activity.request(
                    attributes: RunActivityAttributes(), content: content, pushType: nil)
                await MainActor.run {
                    self.activity = started
                    done(true)
                }
            } catch {
                await MainActor.run { done(false) }
            }
        }
    }

    func update(_ args: [String: Any], done: @escaping FlutterResult) {
        guard let activity = activity else {
            done(nil)
            return
        }
        let content = ActivityContent(state: state(args), staleDate: nil)
        Task {
            await activity.update(content)
            await MainActor.run { done(nil) }
        }
    }

    func end(done: @escaping FlutterResult) {
        activity = nil
        Task {
            await self.endAll()
            await MainActor.run { done(nil) }
        }
    }

    private func endAll() async {
        for running in Activity<RunActivityAttributes>.activities {
            await running.end(nil, dismissalPolicy: .immediate)
        }
    }
}
#endif
