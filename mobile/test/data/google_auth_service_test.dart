import 'package:flutter_test/flutter_test.dart';
import 'package:looprun/core/app_exception.dart';
import 'package:looprun/data/services/google_auth_service.dart';

void main() {
  test('iOS without an iOS client id refuses with "not set up" instead of calling the plugin', () async {
    final service = PluginGoogleAuthService(isIos: true, iosClientId: '');
    await expectLater(
      service.signInForIdToken(),
      throwsA(isA<AppException>().having((e) => e.toString(), 'text', contains(googleNotSetUpMessage))),
    );
  });
}
