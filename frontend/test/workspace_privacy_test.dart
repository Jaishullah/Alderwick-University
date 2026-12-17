import 'package:alderwick_frontend/api.dart';
import 'package:alderwick_frontend/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class SessionFixture extends CampusApi {
  SessionFixture(this.expiresBeforeSignOut);

  final bool expiresBeforeSignOut;
  String? account;

  @override
  Future<void> signIn(String username, String password) async {
    account = username;
  }

  @override
  Future<WorkspaceData> workspace() async {
    if (account == null) throw const ApiError('Session unavailable', 403, 'session_expired');
    return WorkspaceData({
      'username': account,
      'display_name': 'Profile of $account',
      'roles': account == 'first' ? ['student', 'staff'] : ['student'],
    }, []);
  }

  @override
  Future<void> signOut() async {
    account = null;
    if (expiresBeforeSignOut) throw const ApiError('Session expired', 403, 'session_expired');
  }
}

void main() {
  for (final expired in [false, true]) {
    testWidgets('account switch clears prior login and profile, expired=$expired', (tester) async {
      await tester.pumpWidget(MaterialApp(home: Workspace(api: SessionFixture(expired))));
      await tester.pumpAndSettle();

      final fields = find.byType(EditableText);
      final submit = find.widgetWithText(FilledButton, 'Sign in');
      await tester.enterText(fields.at(0), 'first');
      await tester.enterText(fields.at(1), 'fictional');
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(find.textContaining('Profile of first'), findsOneWidget);

      await tester.tap(find.text('Sign out'));
      await tester.pumpAndSettle();
      expect(tester.widget<EditableText>(fields.at(0)).controller.text, isEmpty);
      expect(tester.widget<EditableText>(fields.at(1)).controller.text, isEmpty);
      expect(find.textContaining('Profile of first'), findsNothing);

      await tester.enterText(fields.at(0), 'second');
      await tester.enterText(fields.at(1), 'fictional');
      await tester.tap(submit);
      await tester.pumpAndSettle();
      expect(find.textContaining('Profile of second'), findsOneWidget);
      expect(find.textContaining('Profile of first'), findsNothing);
    });
  }
}
