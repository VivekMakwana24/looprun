import '../../core/format.dart';
import 'gps_health.dart';

/// Where a run stands, for the notification on Android and the Live Activity on iPhone. Both show it on
/// the lock screen while a run is recorded.
class RunProgress {
  const RunProgress({
    required this.distanceM,
    required this.elapsedMs,
    required this.paused,
    required this.health,
  });

  /// What is shown the moment a run starts.
  static const RunProgress starting =
      RunProgress(distanceM: 0, elapsedMs: 0, paused: false, health: GpsHealth.searching);

  final double distanceM;
  final int elapsedMs;
  final bool paused;
  final GpsHealth health;
}

/// The text of the Android notification. Paused runs get Resume and Stop buttons, running ones Pause and Stop.
class RunNotice {
  const RunNotice({required this.title, required this.text, required this.paused});

  final String title;
  final String text;
  final bool paused;

  @override
  bool operator ==(Object other) =>
      other is RunNotice && other.title == title && other.text == text && other.paused == paused;

  @override
  int get hashCode => Object.hash(title, text, paused);
}

const String pausedNoticeText = 'Paused. Tap Resume to carry on, or Stop to finish.';

/// A GPS problem worth showing on the lock screen, or null while GPS is fine.
String? gpsNoteFor(GpsHealth health) {
  switch (health) {
    case GpsHealth.searching:
    case GpsHealth.lost:
      return notificationTextFor(health);
    case GpsHealth.good:
    case GpsHealth.inactive:
      return null;
  }
}

/// "Running · 2.45 km · 12:34" over "Pace 5:08 /km", like the big numbers on the run screen.
RunNotice runNoticeFor(RunProgress p) {
  final figures = '${formatDistance(p.distanceM)} · ${formatDuration(p.elapsedMs)}';
  if (p.paused) {
    return RunNotice(title: 'Paused · $figures', text: pausedNoticeText, paused: true);
  }
  final pace = formatPace(p.elapsedMs, p.distanceM);
  final text = gpsNoteFor(p.health) ?? (pace == noValue ? 'Recording your run' : 'Pace $pace /km');
  return RunNotice(title: 'Running · $figures', text: text, paused: false);
}

/// What the iPhone Live Activity shows. The clock is drawn by iOS itself from [timerStartMs], so it keeps
/// ticking between updates; while paused it shows [elapsed] instead.
Map<String, Object> liveActivityStateFor(RunProgress p, int nowMs) {
  final km = p.distanceM >= 1000;
  return {
    'distance': km ? formatKm(p.distanceM) : '${p.distanceM.round()}',
    'unit': km ? 'km' : 'm',
    'pace': formatPace(p.elapsedMs, p.distanceM),
    'paused': p.paused,
    'elapsed': formatDuration(p.elapsedMs),
    'timerStartMs': nowMs - p.elapsedMs,
    'note': p.paused ? 'Paused' : (gpsNoteFor(p.health) == null ? '' : _shortGpsNote(p.health)),
  };
}

String _shortGpsNote(GpsHealth health) =>
    health == GpsHealth.lost ? 'GPS signal lost' : 'Looking for GPS...';

/// Keeps Live Activity updates to what iOS handles well: at once when the run is paused or resumed or the
/// GPS note changes, otherwise at most every [minGap] while the distance or pace moves. The clock needs no
/// updates.
class LiveActivityThrottle {
  LiveActivityThrottle({this.minGap = const Duration(seconds: 5)});

  final Duration minGap;
  Map<String, Object>? _last;
  int _lastAtMs = 0;

  bool shouldSend(Map<String, Object> state, int nowMs) {
    final last = _last;
    final urgent = last == null ||
        last['paused'] != state['paused'] ||
        last['note'] != state['note'] ||
        last['unit'] != state['unit'] ||
        // While running the clock's start stays put; if it moved, the shown time would be wrong.
        (state['paused'] == false &&
            ((last['timerStartMs'] as int) - (state['timerStartMs'] as int)).abs() > 1500);
    final moved = last != null && (last['distance'] != state['distance'] || last['pace'] != state['pace']);
    if (urgent || (moved && nowMs - _lastAtMs >= minGap.inMilliseconds)) {
      _last = state;
      _lastAtMs = nowMs;
      return true;
    }
    return false;
  }

  void reset() {
    _last = null;
    _lastAtMs = 0;
  }
}
