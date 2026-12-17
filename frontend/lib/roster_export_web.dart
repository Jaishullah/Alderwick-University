import 'dart:html' as html;

void exportRoster(String id,[Map<String,String> filters=const {}]) {
  html.AnchorElement(href: Uri(path:'/reports/section/$id/',queryParameters:{...filters,'csv':'1'}).toString())
    ..download = 'section-roster.csv'
    ..click();
}

void exportDepartments(Map<String,String> filters) {
  final uri = Uri(path:'/api/v1/reports/',queryParameters:{...filters,'export':'csv'});
  html.AnchorElement(href:uri.toString())..download='department-totals.csv'..click();
}
