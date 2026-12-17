import 'dart:async';

import 'package:alderwick_frontend/api.dart';
import 'package:alderwick_frontend/portal.dart';
import 'package:alderwick_frontend/registration_navigation.dart';
import 'package:alderwick_frontend/registration_view.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class RegistrationApi extends Fake implements CampusApi {
  final calls = <Map<String, String>>[];
  final pending = <String, Completer<Map<String, dynamic>>>{};
  final rosters = <String>[];

  @override
  Future<Map<String, dynamic>> fetch(String path,
      [Map<String, String>? query]) async {
    if (path.endsWith('/roster')) {
      rosters.add(path);
      return {
        'rows': [
          {
            'student__name': 'Maya Chen',
            'student__institutional_id': 'ST1',
            'status': 'Enrolled',
          },
        ],
      };
    }
    expect(path, 'portal/enrolment');
    final parameters = query!;
    calls.add({...parameters});
    final page = int.parse(parameters['page']!);
    final search = parameters['q']!;
    if (page == 1 && pending.containsKey(search)) {
      return pending[search]!.future;
    }
    return registrationResults(page: page, hasNext: page < 3);
  }
}

Map<String, dynamic> registrationResults({
  required int page,
  required bool hasNext,
  String title = 'Section',
  int count = 25,
}) =>
    {
      'page': page,
      'has_previous': page > 1,
      'has_next': hasNext,
      'page_size': 25,
      'filters': {
        'campuses': [
          {'id': '5', 'label': 'North Campus'},
          {'id': '6', 'label': 'South Campus'},
        ],
        'terms': [
          {'id': '9', 'label': 'Autumn term'},
        ],
      },
      'records': [
        for (var id = (page - 1) * 25 + 1; id <= (page - 1) * 25 + count; id++)
          {
            'id': id,
            'title': '$title $id',
            'details': {'Course': 'COMP', 'Campus': 'North Campus'},
            'actions': [],
            'can_view_roster': page == 3,
          },
      ],
    };

Future<void> search(WidgetTester tester, String value) async {
  await tester.enterText(find.byType(TextField), value);
  await tester.tap(find.byTooltip('Search'));
  await tester.pump();
}

void main() {
  testWidgets('Roster history checks the current account after session clear',
      (tester) async {
    final api = RegistrationApi();
    final rosterUri = Uri(path: '/registration/sections/51/roster');
    final route = PlatformRouteInformationProvider(
        initialRouteInformation: RouteInformation(uri: rosterUri));
    final navigation = RegistrationNavigation(
        (_) => const Scaffold(body: Text('Workspace')));
    addTearDown(route.dispose);
    addTearDown(navigation.dispose);

    navigation.showSession(
      api,
      WorkspaceData({'username': 'registrar', 'roles': ['registrar']}, []),
    );
    await tester.pumpWidget(MaterialApp.router(
      routeInformationProvider: route,
      routeInformationParser: const RegistrationRouteParser(),
      routerDelegate: navigation,
    ));
    await tester.pumpAndSettle();
    expect(api.rosters, ['sections/51/roster']);
    expect(find.text('Maya Chen'), findsOneWidget);

    navigation.clearSession();
    await tester.pumpAndSettle();
    expect(find.text('Workspace'), findsOneWidget);
    expect(find.text('Maya Chen'), findsNothing);

    await route.didPushRouteInformation(RouteInformation(uri: rosterUri));
    await tester.pumpAndSettle();
    expect(find.text('Workspace'), findsOneWidget);
    expect(find.text('Maya Chen'), findsNothing);
    expect(api.rosters, ['sections/51/roster']);
    expect(tester.takeException(), isNull);
  });

  testWidgets('A late registration search cannot replace current navigation',
      (tester) async {
    final api = RegistrationApi();
    final older = api.pending['old'] = Completer();
    final newer = api.pending['new'] = Completer();
    final title = ValueNotifier('Course registration');
    addTearDown(title.dispose);
    await tester.pumpWidget(MaterialApp(
      home: ValueListenableBuilder<String>(
        valueListenable: title,
        builder: (context, label, child) =>
            PortalPage(api: api, module: 'enrolment', title: label),
      ),
    ));
    await tester.pumpAndSettle();
    expect(api.calls.single, {'page': '1', 'q': ''});

    await search(tester, 'old');
    await search(tester, 'new');
    newer.complete(registrationResults(
        page: 1, hasNext: true, title: 'New result', count: 1));
    await tester.pumpAndSettle();
    older.complete(registrationResults(
        page: 1, hasNext: false, title: 'Old result', count: 1));
    title.value = 'Course registration results';
    await tester.pumpAndSettle();

    expect(find.text('New result 1'), findsOneWidget);
    expect(find.text('Old result 1'), findsNothing);
    await tester.tap(find.text('New result 1'));
    await tester.pumpAndSettle();
    expect(find.text('View roster'), findsNothing);

    await tester.enterText(find.byType(TextField), 'unsubmitted');
    await tester.tap(find.text('Next page'));
    await tester.pumpAndSettle();
    expect(api.calls.last, {'page': '2', 'q': 'new'});
    expect(find.text('Page 2'), findsOneWidget);
  });

  testWidgets('390px registration restores filters, page, and roster offset',
      (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(390, 850);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final api = RegistrationApi();
    var view = const RegistrationView();
    Widget registration(String key) => MaterialApp(
          key: ValueKey(key),
          home: PortalPage(
            api: api,
            module: 'enrolment',
            title: 'Course registration',
            registrationView: view,
            onRegistrationViewChanged: (current) => view = current,
          ),
        );
    await tester.pumpWidget(registration('initial'));
    await tester.pumpAndSettle();

    Future<void> choose(int index, String label) async {
      await tester.tap(find.byType(DropdownButtonFormField<String>).at(index));
      await tester.pumpAndSettle();
      await tester.tap(find.text(label).last);
      await tester.pumpAndSettle();
    }

    await choose(0, 'North Campus');
    await choose(1, 'Autumn term');
    await search(tester, 'COMP');
    await tester.pumpAndSettle();
    for (var i = 0; i < 2; i++) {
      await tester.tap(find.text('Next page'));
      await tester.pumpAndSettle();
    }
    expect(
        api.calls.last, {'page': '3', 'q': 'COMP', 'campus': '5', 'term': '9'});
    expect(find.text('Page 3'), findsOneWidget);

    final list = find.byType(ListView);
    await tester.drag(list, const Offset(0, -200));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Section 55'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('View roster'));
    await tester.pumpAndSettle();
    final originalOffset = tester.widget<ListView>(list).controller!.offset;
    expect(originalOffset, greaterThan(0));
    final originalRequests = api.calls.length;
    await tester.tap(find.text('View roster'));
    await tester.pumpAndSettle();
    expect(api.rosters, ['sections/55/roster']);
    expect(find.text('Maya Chen'), findsOneWidget);

    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(api.calls, hasLength(originalRequests));
    expect(find.text('Page 3'), findsOneWidget);
    expect(find.text('Autumn term'), findsOneWidget);
    expect(find.text('COMP'), findsOneWidget);
    expect(tester.widget<ListView>(list).controller!.offset, originalOffset);

    // Recreate the whole page from the tab's saved view, as after a refresh.
    view = RegistrationView.fromJson(view.toJson());
    await tester.pumpWidget(registration('restored'));
    await tester.pumpAndSettle();
    expect(api.calls.last, {'page': '3', 'q': 'COMP', 'campus': '5', 'term': '9'});
    expect(find.text('Page 3'), findsOneWidget);
    expect(find.text('Autumn term'), findsOneWidget);
    expect(find.text('COMP'), findsOneWidget);
    expect(tester.widget<ListView>(list).controller!.offset, originalOffset);

    await choose(0, 'South Campus');
    expect(
        api.calls.last, {'page': '1', 'q': 'COMP', 'campus': '6', 'term': '9'});
    expect(find.text('Page 1'), findsOneWidget);
    expect(tester.widget<ListView>(list).controller!.offset, 0);
    expect(tester.takeException(), isNull);
  });
}
