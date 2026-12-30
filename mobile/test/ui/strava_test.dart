import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:looprun/data/models/api_exception.dart';
import 'package:looprun/data/models/social_models.dart';
import 'package:looprun/ui/feed/run_detail_screen.dart';
import 'package:looprun/ui/profile/profile_screen.dart';
import 'package:looprun/ui/profile/strava_view_model.dart';

import '../fakes/social_fixtures.dart';
import 'screen_harness.dart';

Future<void> _settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

void main() {
  group('Strava status from the server', () {
    test('parses every field and defaults safely', () {
      final s = StravaStatus.fromJson({
        'available': true,
        'connected': true,
        'athlete_name': 'Vivek M.',
        'last_import_at': 1700000000000,
        'imported_runs': 3,
        'needs_reconnect': false,
        'claims_territory': false,
      });
      expect(s.connected, isTrue);
      expect(s.athleteName, 'Vivek M.');
      expect(s.importedRuns, 3);
      expect(s.claimsTerritory, isFalse);
      final empty = StravaStatus.fromJson({});
      expect(empty.available, isFalse);
      expect(empty.connected, isFalse);
      expect(empty.claimsTerritory, isTrue);
    });

    test('a card from Strava says so; anything else is from the app', () {
      final j = {
        'id': 'r1',
        'user': {'id': 'u1', 'name': 'Vivek'},
        'started_at': 1,
        'status': 'accepted',
        'visibility': 'private',
        'source': 'strava',
      };
      expect(RunCard.fromJson(j).isFromStrava, isTrue);
      expect(RunCard.fromJson({...j, 'source': 'other'}).isFromStrava, isFalse);
      expect(RunCard.fromJson({...j}..remove('source')).source, RunSource.app);
    });
  });

  group('profile Strava section', () {
    testWidgets('hidden while the server has no Strava app', (tester) async {
      final h = Harness();
      await pumpScreen(tester, h, const ProfileScreen());
      await _settle(tester);
      expect(find.byKey(const Key('strava_section')), findsNothing);
    });

    testWidgets('Connect opens Strava; coming back reads the connection again', (tester) async {
      final h = Harness()..api.stravaState = const StravaStatus(available: true);
      final c = await pumpScreen(tester, h, const ProfileScreen());
      await _settle(tester);
      expect(find.text('Not connected.'), findsOneWidget);
      await tester.ensureVisible(find.byKey(const Key('strava_connect_row')));
      await tester.tap(find.byKey(const Key('strava_connect_row')));
      await _settle(tester);
      expect(h.links.opened, [h.api.stravaUrl]);
      expect(c.read(stravaViewModelProvider).waitingForStrava, isTrue);

      h.api.stravaState = const StravaStatus(available: true, connected: true, athleteName: 'Vivek M.');
      await c.read(stravaViewModelProvider.notifier).onResume();
      await _settle(tester);
      expect(find.text('Connected as Vivek M.'), findsOneWidget);
      expect(find.byKey(const Key('strava_disconnect_row')), findsOneWidget);
      expect(find.byKey(const Key('strava_connect_row')), findsNothing);
    });

    testWidgets('a browser that does not open says so', (tester) async {
      final h = Harness()..api.stravaState = const StravaStatus(available: true);
      h.links.result = false;
      await pumpScreen(tester, h, const ProfileScreen());
      await _settle(tester);
      await tester.ensureVisible(find.byKey(const Key('strava_connect_row')));
      await tester.tap(find.byKey(const Key('strava_connect_row')));
      await _settle(tester);
      expect(find.text('Could not open Strava. Is a browser installed?'), findsOneWidget);
    });

    testWidgets('Disconnect asks first, then says what was removed', (tester) async {
      final h = Harness()
        ..api.stravaState = const StravaStatus(available: true, connected: true, athleteName: 'Vivek M.', importedRuns: 2)
        ..api.stravaRemovedRuns = 2;
      await pumpScreen(tester, h, const ProfileScreen());
      await _settle(tester);
      expect(find.textContaining('2 runs from Strava'), findsOneWidget);
      await tester.ensureVisible(find.byKey(const Key('strava_disconnect_row')));
      await tester.tap(find.byKey(const Key('strava_disconnect_row')));
      await _settle(tester);
      await tester.tap(find.byKey(const Key('confirm_strava_disconnect')));
      await _settle(tester);
      expect(find.textContaining('2 runs from Strava removed'), findsOneWidget);
      expect(find.text('Not connected.'), findsOneWidget);
    });

    testWidgets('an expired connection offers to connect again', (tester) async {
      final h = Harness()
        ..api.stravaState = const StravaStatus(available: true, connected: true, needsReconnect: true);
      await pumpScreen(tester, h, const ProfileScreen());
      await _settle(tester);
      expect(find.text('Connect again'), findsOneWidget);
    });

    testWidgets('a server error leaves the section out', (tester) async {
      final h = Harness()..api.stravaError = const ApiException(500, 'x');
      await pumpScreen(tester, h, const ProfileScreen());
      await _settle(tester);
      expect(find.byKey(const Key('strava_section')), findsNothing);
    });
  });

  group('a run from Strava', () {
    testWidgets('its owner sees the route, a Strava chip, and no sharing choices', (tester) async {
      final h = Harness();
      h.api.routes['r1'] = const [(19.07, 72.87), (19.08, 72.88), (19.07, 72.89)];
      final run = card('r1', owner: 'u1', ownerName: 'Vivek', visibility: RunVisibility.private, source: RunSource.strava);
      await pumpScreen(tester, h, RunDetailScreen(runId: 'r1', card: run));
      await _settle(tester);
      expect(find.byKey(const Key('run_route_sketch')), findsOneWidget);
      expect(find.byKey(const Key('detail_route_hidden')), findsNothing);
      expect(find.text('STRAVA'), findsOneWidget);
      await tester.tap(find.byKey(const Key('run_edit_button')));
      await _settle(tester);
      expect(find.byKey(const Key('run_edit_strava_private')), findsOneWidget);
      expect(find.byKey(const Key('run_visibility_public')), findsNothing);
      expect(find.byKey(const Key('run_route_switch')), findsNothing);
    });
  });
}
