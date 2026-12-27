import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:geolocator/geolocator.dart';
import 'package:looprun/data/services/location_service.dart';

void main() {
  test('iOS keeps sending positions with the screen locked (the Dec 19 lake run got none)', () {
    final s = runLocationSettings(TargetPlatform.iOS);
    expect(s, isA<AppleSettings>());
    final a = s as AppleSettings;
    expect(a.allowBackgroundLocationUpdates, isTrue);
    expect(a.pauseLocationUpdatesAutomatically, isFalse);
    expect(a.showBackgroundLocationIndicator, isTrue);
    expect(a.activityType, ActivityType.fitness);
    expect(a.distanceFilter, 0);
  });

  test('Android asks for the best fix every second', () {
    final s = runLocationSettings(TargetPlatform.android);
    expect(s, isA<AndroidSettings>());
    final a = s as AndroidSettings;
    expect(a.accuracy, LocationAccuracy.best);
    expect(a.intervalDuration, const Duration(seconds: 1));
  });
}
