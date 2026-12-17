import 'dart:html' as html;

import 'package:http/http.dart' as http;

http.Client createClient() => http.Client();
Uri get origin => Uri.base;

const _pendingSignOut = 'alderwick.pending-sign-out';

bool get pendingSignOut => html.window.sessionStorage[_pendingSignOut] == '1';

set pendingSignOut(bool value) {
  if (value) {
    html.window.sessionStorage[_pendingSignOut] = '1';
  } else {
    html.window.sessionStorage.remove(_pendingSignOut);
  }
}

void fenceSession(http.Client client) {}

Future<void> clearLocalSession(http.Client client) async {}
