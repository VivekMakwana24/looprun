import 'package:flutter_test/flutter_test.dart';
import 'package:looprun/domain/recorder/gps_health.dart';
import 'package:looprun/domain/recorder/run_notification.dart';

RunProgress progress({
  double m = 2450,
  int ms = 754000,
  bool paused = false,
  GpsHealth health = GpsHealth.good,
}) =>
    RunProgress(distanceM: m, elapsedMs: ms, paused: paused, health: health);

void main() {
  group('runNoticeFor', () {
    test('a run in progress shows distance and time, with the pace underneath', () {
      final n = runNoticeFor(progress());
      expect(n.title, 'Running · 2.45 km · 12:34');
      expect(n.text, 'Pace 5:08 /km');
      expect(n.paused, isFalse);
    });

    test('short distances are in metres, and no pace is made up before 50 m', () {
      final n = runNoticeFor(progress(m: 30, ms: 9000));
      expect(n.title, 'Running · 30 m · 00:09');
      expect(n.text, 'Recording your run');
    });

    test('a GPS problem replaces the pace', () {
      expect(runNoticeFor(progress(health: GpsHealth.searching)).text, contains('Looking for GPS'));
      expect(runNoticeFor(progress(health: GpsHealth.lost)).text, contains('GPS signal lost'));
    });

    test('a paused run says so and offers Resume', () {
      final n = runNoticeFor(progress(paused: true));
      expect(n.title, 'Paused · 2.45 km · 12:34');
      expect(n.text, pausedNoticeText);
      expect(n.paused, isTrue);
    });
  });

  group('liveActivityStateFor', () {
    test('the clock starts when the run started, so iOS can tick it on its own', () {
      final s = liveActivityStateFor(progress(), 1000000);
      expect(s['distance'], '2.45');
      expect(s['unit'], 'km');
      expect(s['pace'], '5:08');
      expect(s['paused'], false);
      expect(s['timerStartMs'], 1000000 - 754000);
      expect(s['note'], '');
    });

    test('paused and GPS states carry a short note', () {
      expect(liveActivityStateFor(progress(paused: true), 0)['note'], 'Paused');
      expect(liveActivityStateFor(progress(m: 400, health: GpsHealth.lost), 0)['unit'], 'm');
      expect(liveActivityStateFor(progress(health: GpsHealth.lost), 0)['note'], 'GPS signal lost');
    });
  });

  group('LiveActivityThrottle', () {
    test('sends the first state, then distance changes at most every 5 seconds', () {
      final t = LiveActivityThrottle();
      var now = 1000000;
      expect(t.shouldSend(liveActivityStateFor(progress(m: 2000, ms: 600000), now), now), isTrue);
      now += 1000;
      expect(t.shouldSend(liveActivityStateFor(progress(m: 2010, ms: 601000), now), now), isFalse);
      now += 4000;
      expect(t.shouldSend(liveActivityStateFor(progress(m: 2030, ms: 605000), now), now), isTrue);
    });

    test('pause and resume are sent at once', () {
      final t = LiveActivityThrottle();
      var now = 1000000;
      t.shouldSend(liveActivityStateFor(progress(ms: 600000), now), now);
      now += 1000;
      expect(t.shouldSend(liveActivityStateFor(progress(ms: 601000, paused: true), now), now), isTrue);
      now += 1000;
      // Paused: the clock's start moves every second, but nothing new is shown.
      expect(t.shouldSend(liveActivityStateFor(progress(ms: 601000, paused: true), now), now), isFalse);
      now += 1000;
      expect(t.shouldSend(liveActivityStateFor(progress(ms: 601000), now), now), isTrue);
    });

    test('nothing is sent while nothing moves: iOS ticks the clock itself', () {
      final t = LiveActivityThrottle();
      var now = 1000000;
      t.shouldSend(liveActivityStateFor(progress(m: 0, ms: 0), now), now);
      for (var i = 1; i <= 20; i++) {
        now += 1000;
        expect(t.shouldSend(liveActivityStateFor(progress(m: 0, ms: i * 1000), now), now), isFalse);
      }
    });
  });
}
