import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/app_exception.dart';
import '../../data/models/api_exception.dart';
import '../../data/models/social_models.dart';
import '../../data/providers.dart';

class StravaState {
  const StravaState({
    this.status,
    this.loading = false,
    this.loadFailed = false,
    this.busy = false,
    this.waitingForStrava = false,
    this.message,
    this.messageSeq = 0,
  });

  /// Null until GET /strava answered.
  final StravaStatus? status;
  final bool loading;
  final bool loadFailed;
  final bool busy;

  /// Strava's page was opened; the next time the app comes back the connection is read again.
  final bool waitingForStrava;

  /// One-shot text for a snackbar; [messageSeq] changes every time a new one is set.
  final String? message;
  final int messageSeq;

  bool get connected => status?.connected == true;

  StravaState copyWith({
    StravaStatus? status,
    bool? loading,
    bool? loadFailed,
    bool? busy,
    bool? waitingForStrava,
    String? message,
    int? messageSeq,
  }) {
    return StravaState(
      status: status ?? this.status,
      loading: loading ?? this.loading,
      loadFailed: loadFailed ?? this.loadFailed,
      busy: busy ?? this.busy,
      waitingForStrava: waitingForStrava ?? this.waitingForStrava,
      message: message ?? this.message,
      messageSeq: messageSeq ?? this.messageSeq,
    );
  }
}

/// The Strava row of the "You" tab: connect, see what came in, disconnect.
class StravaViewModel extends AutoDisposeNotifier<StravaState> {
  bool _alive = true;

  @override
  StravaState build() {
    _alive = true;
    ref.onDispose(() => _alive = false);
    Future<void>.microtask(load);
    return const StravaState(loading: true);
  }

  void _set(StravaState Function(StravaState s) change) {
    if (_alive) state = change(state);
  }

  void _say(String text) => _set((s) => s.copyWith(message: text, messageSeq: s.messageSeq + 1));

  Future<void> load() async {
    _set((s) => s.copyWith(loading: true, loadFailed: false));
    try {
      final status = await ref.read(stravaRepositoryProvider).status();
      final was = state;
      _set((s) => s.copyWith(status: status, loading: false, loadFailed: false, waitingForStrava: false));
      if (was.waitingForStrava && status.connected && !(was.status?.connected ?? false)) {
        _say('Strava is connected. Your runs from the last two weeks are on their way.');
      }
    } catch (_) {
      _set((s) => s.copyWith(loading: false, loadFailed: true));
    }
  }

  /// Called when the app comes back to the front (after Strava's page).
  Future<void> onResume() async {
    if (state.waitingForStrava) await load();
  }

  Future<void> connect() async {
    if (state.busy) return;
    _set((s) => s.copyWith(busy: true));
    try {
      await ref.read(stravaRepositoryProvider).connect();
      _set((s) => s.copyWith(waitingForStrava: true));
    } on ApiException catch (e) {
      _say(e.isNetwork ? "Can't reach the server. Check your connection." : 'Strava could not be connected: ${e.message}');
    } on AppException catch (e) {
      _say(e.message);
    } catch (_) {
      _say('Something went wrong. Please try again.');
    } finally {
      _set((s) => s.copyWith(busy: false));
    }
  }

  Future<void> disconnect() async {
    if (state.busy) return;
    _set((s) => s.copyWith(busy: true));
    try {
      final removed = await ref.read(stravaRepositoryProvider).disconnect();
      _set((s) => s.copyWith(status: StravaStatus(available: s.status?.available ?? true)));
      _say(removed == 0
          ? 'Strava is disconnected.'
          : 'Strava is disconnected. $removed ${removed == 1 ? 'run' : 'runs'} from Strava removed; your cells stay.');
    } on ApiException catch (e) {
      _say(e.isNetwork ? "Can't reach the server. Check your connection." : 'That did not work: ${e.message}');
    } catch (_) {
      _say('Something went wrong. Please try again.');
    } finally {
      _set((s) => s.copyWith(busy: false));
    }
  }
}

final stravaViewModelProvider = NotifierProvider.autoDispose<StravaViewModel, StravaState>(StravaViewModel.new);
