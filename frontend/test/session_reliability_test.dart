import 'dart:async';
import 'dart:convert';

import 'package:alderwick_frontend/api.dart';
import 'package:alderwick_frontend/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

http.Response jsonResponse(Map<String, dynamic> body, [int status = 200]) =>
    http.Response(jsonEncode(body), status);

Matcher failure(String code) =>
    isA<ApiError>().having((error) => error.code, 'error code', code);

class RegistrationSessionFixture extends CampusApi {
  RegistrationSessionFixture({this.expire = false});

  final bool expire;
  final keys = <String>[];
  String? checkedKey;
  String? account = 'student2';

  @override
  Future<WorkspaceData> workspace() async => WorkspaceData({
        'username': account,
        'display_name': account,
        'roles': ['student'],
      }, []);

  @override
  Future<Map<String, dynamic>> fetch(String path,
      [Map<String, String>? query]) async {
    if (path.endsWith('/availability')) {
      return {
        'capacity': 1,
        'enrolled': 1,
        'physically_empty': 0,
        'available_to_you': 0,
        'your_status': 'None',
        'outcome': 'Waitlisted',
        'reason': '',
        'next_action': '',
      };
    }
    if (path.contains('/operations/')) {
      checkedKey = path.split('/').last;
      return {'state': 'unconfirmed'};
    }
    return {
      'page': 1,
      'has_next': false,
      'records': [
        {
          'id': 1,
          'title': 'Data Structures',
          'details': <String, String>{},
          'actions': [
            {'code': 'join', 'label': 'Join section', 'fields': {}},
          ],
        },
      ],
    };
  }

  @override
  Future<Map<String, dynamic>> perform(String module, int id, String action,
      Map<String, String> values) async {
    keys.add(values['operation_key']!);
    if (expire) {
      account = null;
      onSessionExpired?.call();
      throw const ApiError('Expired', 403, 'session_expired');
    }
    if (keys.length == 1) {
      throw const ApiError('Response timed out', null, 'request_timeout');
    }
    return {'saved': true, 'message': 'You are on the waitlist.'};
  }
}

Future<void> openConfirmation(WidgetTester tester,
    RegistrationSessionFixture api) async {
  await tester.pumpWidget(Alderwick(api: api));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Course registration'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Data Structures'));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Join section'));
  await tester.pumpAndSettle();
  expect(find.text('Expected outcome: Waitlisted'), findsOneWidget);
  await tester.tap(find.widgetWithText(FilledButton, 'Join section'));
  await tester.pumpAndSettle();
}

void main() {
  test('network, permissions and expiry produce distinct client decisions', () async {
    final errors = [
      jsonResponse({'code': 'permission_denied', 'detail': 'Denied'}, 403),
      jsonResponse({'code': 'session_expired', 'detail': 'Expired'}, 403),
    ];
    final api = CampusApi(client: MockClient((_) async {
      if (errors.isEmpty) throw http.ClientException('Offline');
      return errors.removeAt(0);
    }));
    addTearDown(api.close);
    var expiries = 0;
    api.onSessionExpired = () => expiries++;
    await expectLater(api.fetch('me'), throwsA(failure('permission_denied')));
    expect(expiries, 0);
    await expectLater(api.fetch('me'), throwsA(failure('session_expired')));
    expect(expiries, 1);
    await expectLater(api.fetch('me'), throwsA(failure('network_error')));
    expect(expiries, 1);
  });

  test('late expiry from a previous session cannot clear a newer sign-in', () async {
    final oldResponse = Completer<http.Response>();
    final api = CampusApi(client: MockClient((request) async {
      if (request.url.path.endsWith('/me/')) return oldResponse.future;
      return jsonResponse({'csrf_token': 'fictional'});
    }));
    addTearDown(api.close);
    var expiries = 0;
    api.onSessionExpired = () => expiries++;
    final ignored = expectLater(api.fetch('me'), throwsA(failure('discarded')));
    await api.signIn('registrar', 'fictional');
    oldResponse.complete(jsonResponse({'code': 'session_expired'}, 403));
    await ignored;
    expect(expiries, 0);
  });

  testWidgets('expiry while submitting removes confirmation and protected pages',
      (tester) async {
    await openConfirmation(tester, RegistrationSessionFixture(expire: true));
    expect(find.byType(AlertDialog), findsNothing);
    expect(find.text('Data Structures'), findsNothing);
    expect(find.text('Your session expired. Sign in again.'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Sign in'), findsOneWidget);
  });

  testWidgets('unknown outcome is checked and a deliberate retry reuses the key',
      (tester) async {
    final api = RegistrationSessionFixture();
    await openConfirmation(tester, api);
    expect(api.keys, [api.checkedKey]);
    await tester.tap(find.text('Retry same request'));
    await tester.pumpAndSettle();
    expect(api.keys, [api.checkedKey, api.checkedKey]);
    expect(find.text('You are on the waitlist.'), findsOneWidget);
  });
}
