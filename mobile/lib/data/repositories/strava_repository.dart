import '../../core/app_exception.dart';
import '../models/social_models.dart';
import '../services/api_service.dart';
import '../services/link_service.dart';

/// Strava sync (docs/STRAVA.md): the server holds the connection and pulls new runs in through Strava's webhook.
/// The phone only starts the connection (opens Strava's page) and shows where it stands.
class StravaRepository {
  StravaRepository({required ApiService api, required LinkService links})
      : _api = api,
        _links = links;
  final ApiService _api;
  final LinkService _links;

  Future<StravaStatus> status() => _api.stravaStatus();

  /// Opens Strava's authorization page (or the Strava app). The server finishes the connection when Strava sends
  /// the browser back to it; the caller reads [status] again when the app comes back to the front.
  Future<void> connect() async {
    final url = await _api.stravaConnectUrl();
    final opened = await _links.open(url);
    if (!opened) throw const AppException('Could not open Strava. Is a browser installed?');
  }

  /// Returns how many imported runs were removed with the connection.
  Future<int> disconnect() => _api.stravaDisconnect();
}
