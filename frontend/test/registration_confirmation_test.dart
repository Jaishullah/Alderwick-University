import 'package:alderwick_frontend/api.dart';
import 'package:alderwick_frontend/portal.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class SeatApi extends Fake implements CampusApi {
  final previewQueries = <Map<String, String>>[];
  final updates = <Map<String, String>>[];

  @override
  Future<Map<String, dynamic>> fetch(String path,
      [Map<String, String>? query]) async {
    if (path == 'portal/enrolment/3/availability') {
      final selection = query ?? {};
      previewQueries.add(selection);
      final swap = selection.containsKey('source');
      return {
        'capacity': 3,
        'enrolled': 2,
        'physically_empty': 1,
        'available_to_you': 0,
        'your_status': 'None',
        'outcome': swap ? 'Blocked' : 'Waitlisted',
        'reason': 'The remaining seat is reserved for the priority programme.',
        'next_action': 'Check again after the reservation release.',
      };
    }
    expect(path, 'portal/enrolment');
    return {
      'page': 1,
      'records': [
        {
          'id': 3,
          'title': 'Priority lecture',
          'details': <String, String>{},
          'actions': [
            {'code': 'join', 'label': 'Join section', 'fields': {}},
            {
              'code': 'swap',
              'label': 'Swap into this section',
              'fields': {
                'source': [
                  {'id': '12', 'label': 'Original seminar'},
                ],
              },
            },
          ],
        },
      ],
    };
  }

  @override
  Future<Map<String, dynamic>> perform(
      String module, int id, String action, Map<String, String> values) async {
    expect((module, id, action), ('enrolment', 3, 'join'));
    updates.add(values);
    return {'message': 'You joined the waitlist.'};
  }
}

Future<void> openSection(WidgetTester tester, SeatApi api) async {
  await tester.pumpWidget(MaterialApp(
    home:
        PortalPage(api: api, module: 'enrolment', title: 'Course registration'),
  ));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Priority lecture'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Join previews the distinct seat counts and confirms its outcome',
      (tester) async {
    final api = SeatApi();
    await openSection(tester, api);
    await tester.tap(find.text('Join section'));
    await tester.pumpAndSettle();
    expect(find.text('Capacity: 3'), findsOneWidget);
    expect(find.text('Enrolled: 2'), findsOneWidget);
    expect(find.text('Physically empty seats: 1'), findsOneWidget);
    expect(find.text('Seats available to you: 0'), findsOneWidget);
    expect(find.text('Expected outcome: Waitlisted'), findsOneWidget);
    expect(api.updates, isEmpty);
    await tester.tap(find.widgetWithText(FilledButton, 'Join section'));
    await tester.pumpAndSettle();
    expect(api.updates, hasLength(1));
    expect(api.updates.single, {
      'expected_status': 'Waitlisted',
      'operation_key': matches(
        RegExp(
            r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'),
      ),
    });
    expect(find.text('You joined the waitlist.'), findsOneWidget);
  });

  testWidgets('Blocked swap explains what to do and keeps the original seat',
      (tester) async {
    final api = SeatApi();
    await openSection(tester, api);
    await tester.tap(find.text('Swap into this section'));
    await tester.pumpAndSettle();
    final source = find.descendant(
      of: find.byType(AlertDialog),
      matching: find.byType(DropdownButtonFormField<String>),
    );
    await tester.tap(source);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Original seminar').last);
    await tester.pumpAndSettle();
    expect(api.previewQueries, [
      {'source': '12'}
    ]);
    expect(
        find.text(
            'Your place in the selected section stays until a swap succeeds.'),
        findsOneWidget);
    expect(find.text('Check again after the reservation release.'),
        findsOneWidget);
    expect(
        tester
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Swap into this section'),
            )
            .onPressed,
        isNull);
    expect(api.updates, isEmpty);
  });
}
