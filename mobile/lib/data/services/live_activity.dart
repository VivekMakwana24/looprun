import 'package:flutter/services.dart';

/// The iPhone Live Activity: the run's distance, time and pace on the lock screen and in the Dynamic Island,
/// drawn by the RunActivity widget extension (see tool/patch_ios_live_activity.py). Does nothing elsewhere,
/// on iPhones older than iOS 16.2, or when Live Activities are switched off for Looprun.
abstract class LiveActivity {
  Future<void> start(Map<String, Object> state);
  Future<void> update(Map<String, Object> state);

  /// Ends every Looprun Live Activity, also one left over from an earlier process.
  Future<void> end();
}

class ChannelLiveActivity implements LiveActivity {
  static const MethodChannel _channel = MethodChannel('looprun/live_activity');

  Future<void> _call(String method, [Object? args]) async {
    try {
      await _channel.invokeMethod<Object?>(method, args);
    } on MissingPluginException {
      // An iOS build made before the Live Activity was added: nothing to show.
    } on PlatformException {
      // Live Activities switched off, or too many of them: the run goes on without one.
    }
  }

  @override
  Future<void> start(Map<String, Object> state) => _call('start', state);

  @override
  Future<void> update(Map<String, Object> state) => _call('update', state);

  @override
  Future<void> end() => _call('end');
}
