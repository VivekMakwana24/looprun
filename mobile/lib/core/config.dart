import 'package:flutter/foundation.dart';

/// Build-time configuration, supplied with --dart-define.
class AppConfig {
  static const String apiBaseUrl =
      String.fromEnvironment('API_BASE_URL', defaultValue: 'http://10.0.2.2:8000');

  /// The dev login (`id_token = "dev:<name>"`). On by default in debug builds, off in profile builds unless
  /// DEV_AUTH=true is passed, and never available in a release build whatever is passed.
  static const bool devAuth =
      !kReleaseMode && bool.fromEnvironment('DEV_AUTH', defaultValue: kDebugMode);

  /// OAuth client of type "Web application": Google returns an ID token with this audience, which the
  /// server verifies. The Android-type client (package app.looprun.looprun + signing SHA-1) lives in the
  /// same Google Cloud project and needs no value here. Override with --dart-define for another project.
  static const String googleServerClientId = String.fromEnvironment(
    'GOOGLE_SERVER_CLIENT_ID',
    defaultValue: '623419287179-qsuu1f445he87kb6bomk1lp40fnmadk9.apps.googleusercontent.com',
  );

  /// OAuth client of type "iOS" (bundle id app.looprun.looprun) in the same Google Cloud project. Required
  /// for Google sign-in on iOS: without it the Google SDK aborts the app, so the sign-in service refuses
  /// with "not set up" instead of calling it. ios/Runner/Info.plist also needs its reversed id as a URL scheme.
  static const String googleIosClientId = String.fromEnvironment('GOOGLE_IOS_CLIENT_ID');

  /// Shown in the location disclosure; must match the host of the map style. The default names the
  /// OpenFreeMap public instance, which the app uses unless MAP_STYLE_URL points elsewhere (then set this too).
  static const String defaultMapTileProvider = 'OpenFreeMap (tiles.openfreemap.org)';
  static const String mapTileProvider =
      String.fromEnvironment('MAP_TILE_PROVIDER', defaultValue: defaultMapTileProvider);
  static const String privacyPolicyUrl =
      String.fromEnvironment('PRIVACY_POLICY_URL', defaultValue: privacyPolicyPlaceholder);

  /// Optional override of the MapLibre style JSON URL. Empty (the default) means OpenFreeMap, chosen by
  /// theme (see networkStyleFor in ui/map/cell_geojson.dart).
  static const String mapStyleUrl = String.fromEnvironment('MAP_STYLE_URL', defaultValue: '');

  /// Where the map opens before the phone's position is known, as "lat,lng". The map moves to the phone's
  /// position as soon as it has one, so this only shows when location is off or slow.
  static const String mapStartCenter =
      String.fromEnvironment('MAP_START_CENTER', defaultValue: defaultMapStartCenter);
  static const String defaultMapStartCenter = '50.0,8.7';

  static const String tileProviderPlaceholder = '[MAP_TILE_PROVIDER]';
  static const String privacyPolicyPlaceholder = '[PRIVACY_POLICY_URL]';
}

/// [raw] ("lat,lng", see [AppConfig.mapStartCenter]) as a point; the Frankfurt default when it is not two
/// valid coordinates.
({double lat, double lng}) parseMapStartCenter(String raw) {
  final parts = raw.split(',');
  if (parts.length == 2) {
    final lat = double.tryParse(parts[0].trim());
    final lng = double.tryParse(parts[1].trim());
    if (lat != null && lng != null && lat.abs() <= 90 && lng.abs() <= 180) {
      return (lat: lat, lng: lng);
    }
  }
  return (lat: 50.0, lng: 8.7);
}

/// What is wrong with a configuration for a release build; empty when it may ship (review F19).
/// A release with any of these would show placeholder text in the location disclosure, talk to the
/// emulator address, or send the session token over plain HTTP.
List<String> releaseConfigProblems({
  required String apiBaseUrl,
  required String mapTileProvider,
  required String privacyPolicyUrl,
  required String mapStyleUrl,
  required String googleServerClientId,
}) {
  final problems = <String>[];
  if (!apiBaseUrl.startsWith('https://')) {
    problems.add('API_BASE_URL must be an https:// address');
  }
  if (mapTileProvider.isEmpty || mapTileProvider == AppConfig.tileProviderPlaceholder) {
    problems.add('MAP_TILE_PROVIDER is not set');
  }
  if (!privacyPolicyUrl.startsWith('https://')) {
    problems.add('PRIVACY_POLICY_URL must be an https:// address');
  }
  if (mapStyleUrl.isNotEmpty && !mapStyleUrl.startsWith('https://')) {
    problems.add('MAP_STYLE_URL must be empty (OpenFreeMap) or an https:// address');
  }
  if (googleServerClientId.isEmpty) {
    problems.add('GOOGLE_SERVER_CLIENT_ID is not set');
  }
  return problems;
}

/// The problems of this build's configuration (see [releaseConfigProblems]).
List<String> currentReleaseConfigProblems() => releaseConfigProblems(
      apiBaseUrl: AppConfig.apiBaseUrl,
      mapTileProvider: AppConfig.mapTileProvider,
      privacyPolicyUrl: AppConfig.privacyPolicyUrl,
      mapStyleUrl: AppConfig.mapStyleUrl,
      googleServerClientId: AppConfig.googleServerClientId,
    );
