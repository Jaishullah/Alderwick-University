import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:alderwick_frontend/api.dart';
import 'package:alderwick_frontend/explore.dart';

class FixtureApi extends CampusApi {
  @override
  Future<Map<String, dynamic>> fetch(String path,
      [Map<String, String>? query]) async {
    if (path == 'directory')
      return {
        'manage': false,
        'people': [
          for (final name in ['Dean', 'Tutor'])
            {
              'id': name == 'Dean' ? 1 : 2,
              'name': name,
              'research': 'AI',
              'specializations': '',
              'expertise': '',
              'teaching': 'Algorithms',
              'supervision': '',
              'qualifications': '',
              'languages': '',
              'office_hours': '',
              'available': false,
              'appointments': [
                {
                  'title': name,
                  'supervisor': name == 'Dean' ? null : 1,
                  'campus': 'North',
                  'faculty': 'Science',
                  'department': 'CS',
                  'starts': '2026-01-01',
                  'ends': null
                }
              ]
            }
        ]
      };
    if (path.endsWith('/roster'))
      return {
        'rows': [
          {
            'student__name': 'Maya Chen',
            'student__institutional_id': 'ST1',
            'status': 'Enrolled'
          }
        ]
      };
    return {
      'total': 1,
      'unique': 1,
      'terms': [],
      'campuses': [],
      'programmes': [],
      'departments': [
        {
          'Campus': 'North',
          'Faculty': 'Science',
          'Department': 'CS',
          'Sections': '1'
        }
      ],
      'sections': [
        {
          'id': 1,
          'campus': 'North',
          'department': 'CS',
          'partners': [],
          'programmes': ['BSc'],
          'name': 'Algorithms A',
          'instructor': 'Tutor',
          'workload': 1,
          'kind': 'Lecture',
          'enrolled': 1,
          'capacity': 20,
          'seats': 19,
          'waiting': 0,
          'dropped': 0
        }
      ]
    };
  }
}

void main() {
  for (final width in [390.0, 1280.0]) {
    testWidgets('Chart and department drill-down at width $width',
        (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = Size(width, 850);
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final api = FixtureApi();
      addTearDown(api.close);
      Future<void> screen(String name, String path) async {
        await tester.pumpWidget(MaterialApp(
            home: Explore(
                key: ValueKey(name), api: api, title: name, path: path)));
        await tester.pumpAndSettle();
      }

      await screen('Staff directory', 'directory');
      await tester.enterText(find.byType(TextField), 'Dean');
      await tester.pumpAndSettle();
      expect(find.text('Tutor'), findsNothing);
      await screen('Organization chart', 'directory');
      await tester.tap(find.text('Dean').first);
      await tester.pumpAndSettle();
      expect(find.text('Tutor'), findsWidgets);
      await screen('Department reports', 'reports');
      for (final label in ['North', 'Science', 'CS', 'BSc', 'Algorithms A']) {
        final target = find.text(label).first;
        await tester.ensureVisible(target);
        await tester.pumpAndSettle();
        await tester.tap(target);
        await tester.pumpAndSettle();
      }
      expect(find.text('Maya Chen'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
