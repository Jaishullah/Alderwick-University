import 'dart:io';
import 'package:alderwick_frontend/api.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('native client restores and revokes demo sessions', () async {
    // Use real HTTP against the seeded local test server.
    HttpOverrides.global = null;
    final store = <String, Map<String, String>>{};
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(const MethodChannel('edu.alderwick/session'),
            (call) async {
      if (call.method == 'read') return store[call.arguments];
      store[call.arguments['origin']] =
          Map<String, String>.from(call.arguments['cookies']);
      return null;
    });
    for (final role in ['registrar', 'student']) {
      var api = CampusApi();
      await api.signIn(role, 'Alderwick-Demo-2026');
      expect((await api.workspace()).profile['username'], role);
      api.close();
      api = CampusApi();
      expect((await api.workspace()).profile['username'], role);
      final people = (await api.fetch('directory'))['people'] as List;
      expect(people.any((p) => p['expertise'].contains('Cybersecurity')), true);
      final sections = (await api.fetch('reports'))['sections'] as List;
      if (role == 'registrar') {
        expect(
            (await api
                .fetch('sections/${sections.first['id']}/roster'))['rows'],
            isList);
      } else {
        expect(sections, isEmpty);
        await expectLater(api.fetch('sections/1/roster'),
            throwsA(isA<ApiError>().having((e) => e.status, 'status', 404)));
      }
      await api.signOut();
      await expectLater(api.workspace(), throwsA(isA<ApiError>()));
      api.close();
    }
  }, skip: !const bool.fromEnvironment('LIVE_API'));
}
