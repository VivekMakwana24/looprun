import 'dart:async';

import 'package:flutter_foreground_task/flutter_foreground_task.dart';

import '../../domain/recorder/run_notification.dart';
import 'live_activity.dart';

/// Something the user did in the run notification.
enum ForegroundAction { stop, pause, resume }

/// Keeps the app process alive (Android foreground service, type location) while a run is recorded, and
/// shows the run on the lock screen: a notification with distance, time and pace and Pause/Resume and Stop
/// buttons on Android, a Live Activity on iPhone. GPS fixes are collected by the main isolate; the service
/// only holds the process and the notification.
abstract class ForegroundService {
  Future<void> start(RunProgress progress);

  /// Shows the latest figures. Cheap to call every second: unchanged text is not sent again.
  Future<void> update(RunProgress progress);
  Future<void> stop();

  /// Stops a service left over from a previous process, if one is running.
  Future<void> stopIfRunning();

  /// Taps on the notification's buttons.
  Stream<ForegroundAction> get actions;
}

const String _stopButtonId = 'looprun_stop';
const String _pauseButtonId = 'looprun_pause';
const String _resumeButtonId = 'looprun_resume';

List<NotificationButton> _buttonsFor(RunNotice notice) => [
      notice.paused
          ? const NotificationButton(id: _resumeButtonId, text: 'Resume')
          : const NotificationButton(id: _pauseButtonId, text: 'Pause'),
      const NotificationButton(id: _stopButtonId, text: 'Stop'),
    ];

/// Call once from main() before runApp.
void initForegroundTask() {
  // Lets the service isolate send data (the buttons) to the main isolate.
  FlutterForegroundTask.initCommunicationPort();
  FlutterForegroundTask.init(
    androidNotificationOptions: AndroidNotificationOptions(
      // A new channel: the old 'looprun_recording' one was LOW importance, which many phones hide from the
      // lock screen as a "silent" notification. Channel settings cannot be raised after they are created.
      channelId: 'looprun_run',
      channelName: 'Run in progress',
      channelDescription: 'Your distance, time and pace on the lock screen while Looprun records a run.',
      channelImportance: NotificationChannelImportance.DEFAULT,
      priority: NotificationPriority.DEFAULT,
      // No sound or buzz: the figures change every second.
      playSound: false,
      enableVibration: false,
      onlyAlertOnce: true,
      showWhen: false,
      visibility: NotificationVisibility.VISIBILITY_PUBLIC,
    ),
    iosNotificationOptions: const IOSNotificationOptions(
      // iPhone shows the run as a Live Activity instead (see LiveActivity).
      showNotification: false,
      playSound: false,
    ),
    foregroundTaskOptions: ForegroundTaskOptions(
      eventAction: ForegroundTaskEventAction.nothing(),
      autoRunOnBoot: false,
      allowWakeLock: true,
      allowWifiLock: false,
      // The recorder lives in the main isolate, so a restarted empty service would be useless.
      allowAutoRestart: false,
      stopWithTask: true,
    ),
  );
}

/// Entry point of the service isolate. Must stay top level.
@pragma('vm:entry-point')
void looprunServiceCallback() {
  FlutterForegroundTask.setTaskHandler(LooprunTaskHandler());
}

/// Does no recording: location is read in the main isolate. It only forwards the button presses.
class LooprunTaskHandler extends TaskHandler {
  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {}

  @override
  void onRepeatEvent(DateTime timestamp) {}

  @override
  Future<void> onDestroy(DateTime timestamp, bool isTimeout) async {}

  @override
  void onNotificationButtonPressed(String id) {
    if (id == _stopButtonId || id == _pauseButtonId || id == _resumeButtonId) {
      FlutterForegroundTask.sendDataToMain(id);
    }
  }
}

/// The Android foreground service and notification, plus the Live Activity on iPhone ([liveActivity]).
class DeviceForegroundService implements ForegroundService {
  DeviceForegroundService({this.liveActivity, int Function()? nowMs})
      : _nowMs = nowMs ?? (() => DateTime.now().millisecondsSinceEpoch);

  /// Set on iPhone only.
  final LiveActivity? liveActivity;
  final int Function() _nowMs;

  final StreamController<ForegroundAction> _actions =
      StreamController<ForegroundAction>.broadcast();
  final LiveActivityThrottle _throttle = LiveActivityThrottle();
  bool _listening = false;
  RunNotice? _shown;

  void _onTaskData(Object data) {
    switch (data) {
      case _stopButtonId:
        _actions.add(ForegroundAction.stop);
      case _pauseButtonId:
        _actions.add(ForegroundAction.pause);
      case _resumeButtonId:
        _actions.add(ForegroundAction.resume);
    }
  }

  @override
  Stream<ForegroundAction> get actions {
    if (!_listening) {
      _listening = true;
      FlutterForegroundTask.addTaskDataCallback(_onTaskData);
    }
    return _actions.stream;
  }

  @override
  Future<void> start(RunProgress progress) async {
    final live = liveActivity;
    if (live != null) {
      _throttle.reset();
      final state = liveActivityStateFor(progress, _nowMs());
      _throttle.shouldSend(state, _nowMs());
      await live.start(state);
    }
    if (await FlutterForegroundTask.isRunningService) return;
    final notice = runNoticeFor(progress);
    final result = await FlutterForegroundTask.startService(
      serviceId: 4711,
      serviceTypes: [ForegroundServiceTypes.location],
      notificationTitle: notice.title,
      notificationText: notice.text,
      // The white hexagon runner (drawable ic_stat_looprun, named in AndroidManifest.xml).
      notificationIcon: const NotificationIcon(metaDataName: 'app.looprun.NOTIFICATION_ICON'),
      notificationButtons: _buttonsFor(notice),
      callback: looprunServiceCallback,
    );
    if (result is ServiceRequestFailure) {
      throw StateError('Could not start the recording service: ${result.error}');
    }
    _shown = notice;
  }

  @override
  Future<void> update(RunProgress progress) async {
    final live = liveActivity;
    if (live != null) {
      final now = _nowMs();
      final state = liveActivityStateFor(progress, now);
      if (_throttle.shouldSend(state, now)) await live.update(state);
    }
    final notice = runNoticeFor(progress);
    if (notice == _shown) return;
    if (!await FlutterForegroundTask.isRunningService) return;
    _shown = notice;
    await FlutterForegroundTask.updateService(
      notificationTitle: notice.title,
      notificationText: notice.text,
      notificationButtons: _buttonsFor(notice),
    );
  }

  @override
  Future<void> stop() async {
    _shown = null;
    _throttle.reset();
    try {
      await liveActivity?.end();
    } finally {
      await FlutterForegroundTask.stopService();
    }
  }

  @override
  Future<void> stopIfRunning() async {
    _shown = null;
    try {
      await liveActivity?.end();
    } catch (_) {}
    if (await FlutterForegroundTask.isRunningService) {
      await FlutterForegroundTask.stopService();
    }
  }
}
