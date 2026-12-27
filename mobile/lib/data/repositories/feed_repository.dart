import '../../core/app_exception.dart';
import '../models/api_exception.dart';
import '../models/social_models.dart';
import '../services/social_api.dart';
import 'text_rules.dart';

/// Run cards (feed and own history), kudos and comments.
class FeedRepository {
  FeedRepository({required SocialApi api}) : _api = api;
  final SocialApi _api;

  Future<PagedResult<RunCard>> feed({String? cursor}) => _api.feed(cursor: cursor);

  /// The Discover wall: the feed plus runs shared with everybody. A server from before design v2 does not know
  /// the route (a 404 without an error code): the wall then shows the feed.
  Future<PagedResult<RunCard>> discover({String? cursor}) async {
    try {
      return await _api.discover(cursor: cursor);
    } on ApiException catch (e) {
      if (e.statusCode == 404 && e.code == null) return _api.feed(cursor: cursor);
      rethrow;
    }
  }

  static const maxTitleLength = 60;
  static const maxDescriptionLength = 200;

  /// The text a title would be sent as ('' clears it), or an [AppException] saying what is wrong.
  static String checkTitle(String raw) {
    final text = raw.replaceAll(RegExp(r'\s+'), ' ').trim();
    if (codePointLength(text) > maxTitleLength) throw const AppException('A title can have at most 60 characters.');
    if (hasForbiddenCharacter(text)) throw const AppException('That title has characters that cannot be sent.');
    return text;
  }

  /// The text a description would be sent as ('' clears it), or an [AppException] saying what is wrong.
  static String checkDescription(String raw) {
    final text = raw.replaceAll(RegExp(r'[\r\t]+'), ' ').trim();
    if (codePointLength(text) > maxDescriptionLength) {
      throw const AppException('A description can have at most 200 characters.');
    }
    if (hasForbiddenCharacter(text.replaceAll('\n', ' '))) {
      throw const AppException('That description has characters that cannot be sent.');
    }
    return text;
  }

  /// Names a run and sets who sees it. Title and description are checked first.
  Future<RunCard> updateRun(
    String runId, {
    String? title,
    String? description,
    String? visibility,
    bool? routeShared,
  }) =>
      _api.updateRun(
        runId,
        RunUpdate(
          title: title == null ? null : checkTitle(title),
          description: description == null ? null : checkDescription(description),
          visibility: visibility,
          routeShared: routeShared,
        ),
      );

  /// The shared route of a run, or an empty list when there is none to show.
  Future<List<(double, double)>> route(String runId) => _api.runRoute(runId);

  /// The caller's own runs, newest first.
  Future<PagedResult<RunCard>> history({String? cursor}) => _api.runHistory(cursor: cursor);

  /// One of the caller's own runs as a card, looked for in the first [maxPages] pages of the history; null when
  /// it is not there. The contract has no single-card route, and kudos and comment notifications are about own runs.
  Future<RunCard?> ownCard(String runId, {int maxPages = 3}) async {
    String? cursor;
    for (var i = 0; i < maxPages; i++) {
      final page = await _api.runHistory(cursor: cursor);
      for (final c in page.items) {
        if (c.id == runId) return c;
      }
      cursor = page.nextCursor;
      if (cursor == null || cursor.isEmpty) return null;
    }
    return null;
  }

  /// Gives ([give] true) or removes kudos. Idempotent on the server.
  Future<KudosState> setKudos(String runId, bool give) =>
      give ? _api.giveKudos(runId) : _api.removeKudos(runId);

  Future<PagedResult<Comment>> comments(String runId, {String? cursor}) =>
      _api.comments(runId, cursor: cursor);

  /// The text a comment would be sent as, or an [AppException] saying what is wrong.
  static String checkComment(String raw) {
    final text = raw.replaceAll(RegExp(r'[\r\n\t]+'), ' ').trim();
    if (text.isEmpty) throw const AppException('Write something first.');
    if (codePointLength(text) > maxCommentLength) {
      throw const AppException('Comments can have at most 500 characters.');
    }
    if (hasForbiddenCharacter(text)) throw const AppException('That text has characters that cannot be sent.');
    return text;
  }

  Future<Comment> addComment(String runId, String raw) async => _api.addComment(runId, checkComment(raw));

  /// The author and the owner of the run may delete; a comment that is already gone is fine.
  Future<void> deleteComment(String runId, String commentId) => _api.deleteComment(runId, commentId);
}
