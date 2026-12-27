import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';

import '../../domain/recorder/run_recorder.dart';

/// Reads the device position. Permission prompts are not part of it (see `PermissionService`).
abstract class LocationService {
  /// Whether the device location switch is on.
  Future<bool> isEnabled();

  /// Continuous fixes, roughly one per second. Cancel the subscription to stop GPS.
  Stream<GeoFix> fixes();

  /// One high-accuracy fix.
  Future<GeoFix> currentPosition();

  /// False when the user gave Looprun only approximate location (iOS 14+ "Precise: Off", Android 12+
  /// "Approximate"). Positions are then hundreds of metres off and no run could be measured.
  Future<bool> isPrecise();
}

/// Settings of the run's position stream.
///
/// iOS: background updates must be allowed explicitly, otherwise iOS suspends the app as soon as the screen
/// locks and the run gets no points until it is unlocked (the Dec 19 lake run: a straight line across the
/// lake and 0 km). It also needs UIBackgroundModes=location in Info.plist (tool/patch_ios.py); without it the
/// plugin quietly leaves background updates off. The blue location pill shows while a run records.
/// Android: the foreground service of type location keeps the process and its location access alive.
LocationSettings runLocationSettings(TargetPlatform platform) {
  switch (platform) {
    case TargetPlatform.iOS:
    case TargetPlatform.macOS:
      return AppleSettings(
        accuracy: LocationAccuracy.bestForNavigation,
        distanceFilter: 0,
        activityType: ActivityType.fitness,
        pauseLocationUpdatesAutomatically: false,
        allowBackgroundLocationUpdates: true,
        showBackgroundLocationIndicator: true,
      );
    default:
      return AndroidSettings(
        accuracy: LocationAccuracy.best,
        distanceFilter: 0,
        intervalDuration: const Duration(seconds: 1),
      );
  }
}

class GeolocatorLocationService implements LocationService {
  GeoFix _toFix(Position p) => GeoFix(
        lat: p.latitude,
        lng: p.longitude,
        t: p.timestamp.millisecondsSinceEpoch,
        acc: p.accuracy,
        isMock: p.isMocked,
      );

  @override
  Future<bool> isEnabled() => Geolocator.isLocationServiceEnabled();

  @override
  Stream<GeoFix> fixes() {
    return Geolocator.getPositionStream(locationSettings: runLocationSettings(defaultTargetPlatform)).map(_toFix);
  }

  @override
  Future<GeoFix> currentPosition() async {
    final p = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(accuracy: LocationAccuracy.high),
    );
    return _toFix(p);
  }

  @override
  Future<bool> isPrecise() async {
    try {
      return await Geolocator.getLocationAccuracy() != LocationAccuracyStatus.reduced;
    } catch (_) {
      return true; // unknown (older OS): do not block the run
    }
  }
}
