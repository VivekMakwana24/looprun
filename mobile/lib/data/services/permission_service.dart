import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';
import 'package:flutter_foreground_task/flutter_foreground_task.dart';

/// Wraps runtime permission prompts so screens (and tests) never talk to plugins directly.
abstract class PermissionService {
  /// True when foreground location permission is already granted. Never prompts.
  Future<bool> hasLocation();

  /// Prompts for foreground location (and notifications) if needed. Returns true when location is granted.
  /// Must only be called after the disclosure screen was accepted.
  Future<bool> requestLocation();

  /// Whether Looprun may show notifications (Android 13+ asks). Never prompts. The recording
  /// notification and its Stop button only appear when this is true.
  Future<bool> notificationsAllowed();

  /// Android: true when battery optimisation still applies to Looprun. Some phones (Xiaomi, Samsung, OnePlus
  /// and others) then pause or kill even a foreground service with the screen off, and the run loses GPS
  /// points. False on iOS and when it cannot be checked. Never prompts.
  Future<bool> batteryRestricted();

  /// Opens the system list where the user can let Looprun run without battery optimisation.
  Future<void> openBatterySettings();
}

class DevicePermissionService implements PermissionService {
  @override
  Future<bool> hasLocation() async {
    final p = await Geolocator.checkPermission();
    return p == LocationPermission.always || p == LocationPermission.whileInUse;
  }

  @override
  Future<bool> requestLocation() async {
    var p = await Geolocator.checkPermission();
    if (p == LocationPermission.denied) {
      p = await Geolocator.requestPermission();
    }
    final granted = p == LocationPermission.always || p == LocationPermission.whileInUse;
    if (granted) {
      try {
        await FlutterForegroundTask.requestNotificationPermission();
      } catch (_) {
        // Notification permission is best effort; the service still runs without it.
      }
    }
    return granted;
  }

  @override
  Future<bool> notificationsAllowed() async {
    try {
      return await FlutterForegroundTask.checkNotificationPermission() == NotificationPermission.granted;
    } catch (_) {
      return true; // unknown: do not warn about something we could not check
    }
  }

  @override
  Future<bool> batteryRestricted() async {
    if (defaultTargetPlatform != TargetPlatform.android) return false;
    try {
      return !await FlutterForegroundTask.isIgnoringBatteryOptimizations;
    } catch (_) {
      return false;
    }
  }

  @override
  Future<void> openBatterySettings() async {
    try {
      await FlutterForegroundTask.openIgnoreBatteryOptimizationSettings();
    } catch (_) {}
  }
}
