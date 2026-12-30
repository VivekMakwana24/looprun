import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../core/config.dart';
import 'auth/session_expiry_policy.dart';
import 'auth/session_holder.dart';
import 'db/app_database.dart';
import 'db/connection.dart';
import 'db/drift_run_store.dart';
import 'db/run_store.dart';
import 'repositories/auth_repository.dart';
import 'repositories/battle_repository.dart';
import 'repositories/cell_repository.dart';
import 'repositories/feed_repository.dart';
import 'repositories/location_repository.dart';
import 'repositories/notification_repository.dart';
import 'repositories/profile_repository.dart';
import 'repositories/report_repository.dart';
import 'repositories/run_repository.dart';
import 'repositories/strava_repository.dart';
import 'repositories/theme_repository.dart';
import 'repositories/user_repository.dart';
import 'services/api_service.dart';
import 'services/foreground_service.dart';
import 'services/google_auth_service.dart';
import 'services/link_service.dart';
import 'services/live_service.dart';
import 'services/location_service.dart';
import 'services/permission_service.dart';
import 'services/token_store.dart';
import 'upload/drift_upload_store.dart';
import 'upload/upload_queue.dart';

/// Dependency injection for the data layer. Tests override these providers with fakes.

// ---------------------------------------------------------------- services

/// Overridden in main() (and in tests) with the loaded instance.
final preferencesProvider = Provider<SharedPreferences>(
  (ref) => throw UnimplementedError('preferencesProvider must be overridden'),
);

final tokenStoreProvider = Provider<TokenStore>((ref) => SecureTokenStore());

/// Whether the dev login exists in this build: on in debug builds, never in release (see [AppConfig.devAuth]).
/// Tests override it.
final devAuthEnabledProvider = Provider<bool>((ref) => AppConfig.devAuth);

/// The server address, shown next to "can't reach the server" in debug builds only (it tells a developer
/// at once that the app points at the wrong machine). Null in release builds. Tests override it.
final apiBaseUrlHintProvider = Provider<String?>((ref) => kDebugMode ? AppConfig.apiBaseUrl : null);

/// Address of the Privacy Policy (build setting PRIVACY_POLICY_URL). Tests override it.
final privacyPolicyUrlProvider = Provider<String>((ref) => AppConfig.privacyPolicyUrl);

final linkServiceProvider = Provider<LinkService>((ref) => UrlLauncherLinkService());

final googleAuthServiceProvider =
    Provider<GoogleAuthService>((ref) => PluginGoogleAuthService());

final permissionServiceProvider =
    Provider<PermissionService>((ref) => DevicePermissionService());

final locationServiceProvider =
    Provider<LocationService>((ref) => GeolocatorLocationService());

final foregroundServiceProvider =
    Provider<ForegroundService>((ref) => AndroidForegroundService());

final liveServiceProvider =
    Provider<LiveService>((ref) => SocketLiveService(baseUrl: AppConfig.apiBaseUrl));

final appDatabaseProvider = Provider<AppDatabase>((ref) {
  final db = AppDatabase(openLooprunConnection());
  ref.onDispose(db.close);
  return db;
});

/// The signed-in account at the moment of the call. Local data is scoped by it, so it is read lazily.
String? _currentUserId(Ref ref) => ref.read(authRepositoryProvider).current?.user.id;

final runStoreProvider = Provider<RunStore>(
  (ref) => DriftRunStore(ref.watch(appDatabaseProvider), () => _currentUserId(ref)),
);

final uploadStoreProvider = Provider<UploadStore>(
  (ref) => DriftUploadStore(ref.watch(appDatabaseProvider), () => _currentUserId(ref)),
);

/// The access token shared by the auth repository (writes) and the API client (reads). See [SessionHolder].
final sessionHolderProvider = Provider<SessionHolder>((ref) => SessionHolder());

final Provider<ApiService> apiServiceProvider = Provider<ApiService>((ref) {
  return DioApiService(
    baseUrl: AppConfig.apiBaseUrl,
    // Never ref.read(authRepositoryProvider) here: that provider is built from this one, and Riverpod
    // throws CircularDependencyError on such a read in debug builds (every request failed).
    tokenProvider: () => ref.read(sessionHolderProvider).token,
    onUnauthorized: () => ref.read(sessionExpiryPolicyProvider).onUnauthorized(),
  );
});

/// The rule for when a 401 signs the user out lives in [SessionExpiryPolicy] (unit tested).
final Provider<SessionExpiryPolicy> sessionExpiryPolicyProvider = Provider<SessionExpiryPolicy>((ref) {
  return SessionExpiryPolicy(
    isRecording: () => ref.read(runRepositoryProvider).isRecording,
    lastStoppedAtMs: () => ref.read(runRepositoryProvider).lastStoppedAtMs,
    expire: () => unawaited(ref.read(authRepositoryProvider).expireSession()),
  );
});

final uploadQueueProvider = Provider<UploadQueue>((ref) {
  final queue = UploadQueue(
    store: ref.watch(uploadStoreProvider),
    api: ref.watch(apiServiceProvider),
    currentUserId: () => _currentUserId(ref),
  );
  // After a 401 the queue waits; a new sign-in releases it.
  final sub = ref.read(authRepositoryProvider).changes.listen((session) {
    if (session == null) return;
    ref.read(sessionExpiryPolicyProvider).clear();
    queue.resumeAfterAuth();
    // queue.tick() directly: reading runRepositoryProvider here would be a cycle (it watches this provider).
    unawaited(queue.tick().then<void>((_) {}, onError: (Object _) {}));
  });
  ref.onDispose(sub.cancel);
  return queue;
});

// ---------------------------------------------------------------- repositories

final Provider<AuthRepository> authRepositoryProvider = Provider<AuthRepository>((ref) {
  final repo = AuthRepository(
    api: ref.watch(apiServiceProvider),
    tokens: ref.watch(tokenStoreProvider),
    google: ref.watch(googleAuthServiceProvider),
    holder: ref.watch(sessionHolderProvider),
  );
  ref.onDispose(repo.dispose);
  return repo;
});

final Provider<RunRepository> runRepositoryProvider = Provider<RunRepository>((ref) {
  final repo = RunRepository(
    store: ref.watch(runStoreProvider),
    location: ref.watch(locationServiceProvider),
    permissions: ref.watch(permissionServiceProvider),
    foreground: ref.watch(foregroundServiceProvider),
    uploads: ref.watch(uploadQueueProvider),
    api: ref.watch(apiServiceProvider),
  );
  ref.onDispose(repo.dispose);
  return repo;
});

final cellRepositoryProvider = Provider<CellRepository>((ref) {
  final repo = CellRepository(
    api: ref.watch(apiServiceProvider),
    live: ref.watch(liveServiceProvider),
    tokenProvider: () => ref.read(authRepositoryProvider).token,
  );
  ref.onDispose(repo.dispose);
  return repo;
});

final profileRepositoryProvider = Provider<ProfileRepository>((ref) {
  return ProfileRepository(
    api: ref.watch(apiServiceProvider),
    prefs: ref.watch(preferencesProvider),
    runs: ref.watch(runStoreProvider),
    location: ref.watch(locationServiceProvider),
    permissions: ref.watch(permissionServiceProvider),
    currentUserId: () => _currentUserId(ref),
  );
});

// Phase 1a. Each one is built from apiServiceProvider only (never from another repository), so none of
// them can close a dependency cycle through the auth repository. provider_graph_test reads them all.

final feedRepositoryProvider =
    Provider<FeedRepository>((ref) => FeedRepository(api: ref.watch(apiServiceProvider)));

final userRepositoryProvider =
    Provider<UserRepository>((ref) => UserRepository(api: ref.watch(apiServiceProvider)));

final battleRepositoryProvider =
    Provider<BattleRepository>((ref) => BattleRepository(api: ref.watch(apiServiceProvider)));

final notificationRepositoryProvider = Provider<NotificationRepository>(
    (ref) => NotificationRepository(api: ref.watch(apiServiceProvider)));

final reportRepositoryProvider =
    Provider<ReportRepository>((ref) => ReportRepository(api: ref.watch(apiServiceProvider)));

final stravaRepositoryProvider = Provider<StravaRepository>(
    (ref) => StravaRepository(api: ref.watch(apiServiceProvider), links: ref.watch(linkServiceProvider)));

final themeRepositoryProvider = Provider<ThemeRepository>((ref) {
  return ThemeRepository(prefs: ref.watch(preferencesProvider));
});

final locationRepositoryProvider = Provider<LocationRepository>((ref) {
  return LocationRepository(
    location: ref.watch(locationServiceProvider),
    permissions: ref.watch(permissionServiceProvider),
  );
});

/// Keeps the upload queue ticking while it is watched (the home screen watches it).
final uploadTickerProvider = Provider<void>((ref) {
  final runs = ref.watch(runRepositoryProvider);
  final policy = ref.watch(sessionExpiryPolicyProvider);
  final timer = Timer.periodic(const Duration(seconds: 5), (_) {
    policy.recheck();
    unawaited(runs.tickUploads());
  });
  ref.onDispose(timer.cancel);
  unawaited(runs.tickUploads());
});
