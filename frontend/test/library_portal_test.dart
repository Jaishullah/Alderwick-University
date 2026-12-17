import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:alderwick_frontend/api.dart';
import 'package:alderwick_frontend/portal.dart';

class CatalogueApi extends Fake implements CampusApi {
  final calls = <int>[];

  @override
  Future<Map<String, dynamic>> fetch(String path, [Map<String, String>? query]) async {
    final page = int.parse(query!['page']!);
    calls.add(page);
    return {
      'page': page,
      'has_next': page == 1,
      'records': [
        {'id':page, 'title':'Book $page','details':{'Branch':'North Library'}, 'actions':[]}
      ],
    };
  }
}

void main() {
  testWidgets('Catalogue pages preserve the query and show the next result', (tester) async {
    final api = CatalogueApi();
    await tester.pumpWidget(MaterialApp(home:PortalPage(api:api,module:'library',title:'Library catalogue')));
    await tester.pumpAndSettle();
    expect(find.text('Book 1'), findsOneWidget);
    await tester.tap(find.text('Next page'));
    await tester.pumpAndSettle();
    expect(find.text('Book 2'), findsOneWidget);
    expect(api.calls, [1,2]);
  });
}
