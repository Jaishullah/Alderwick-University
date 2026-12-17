import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:http/io_client.dart';

Uri get origin {
  const address = String.fromEnvironment('API_BASE_URL',
      defaultValue: kDebugMode ? 'http://10.0.2.2:8000' : '');
  final uri = Uri.tryParse(address);
  if (uri == null ||
      uri.host.isEmpty ||
      uri.userInfo.isNotEmpty ||
      !(uri.scheme == 'https' || kDebugMode && uri.scheme == 'http')) {
    throw http.ClientException('Configure a valid API_BASE_URL.');
  }
  return uri;
}

http.Client createClient() => SessionClient();

bool get pendingSignOut => false;
set pendingSignOut(bool value) {}

void fenceSession(http.Client client) {
  if (client is SessionClient) client.generation++;
}

Future<void> clearLocalSession(http.Client client) async {
  if (client is SessionClient) {
    client.generation++;
    await client.storage.invokeMethod('write', {
      'origin': origin.origin,
      'cookies': <String, String>{},
    });
  }
}

class SessionClient extends http.BaseClient {
  final inner = IOClient();
  final storage = const MethodChannel('edu.alderwick/session');
  int generation = 0;
  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) async {
    final session = generation;
    final server = origin.origin;
    if (request.url.origin != server)
      throw http.ClientException('Unexpected API origin.');
    request.followRedirects = false;
    final jar =
        await storage.invokeMapMethod<String, String>('read', server) ?? {};
    if (generation != session) throw http.ClientException('Session changed.');
    request.headers['Origin'] = server;
    request.headers['Cookie'] =
        jar.entries.map((e) => '${e.key}=${e.value}').join('; ');
    final response = await inner.send(request);
    final raw = response.headers['set-cookie'];
    if (raw != null && generation == session) {
      final latest = await storage.invokeMapMethod<String, String>('read', server) ?? {};
      if (generation != session) return response;
      for (final header
          in raw.split(RegExp(r',(?=\s*(?:sessionid|csrftoken)=)'))) {
        final cookie = Cookie.fromSetCookieValue(header.trim());
        if (!['sessionid', 'csrftoken'].contains(cookie.name)) continue;
        if (cookie.value.isEmpty || cookie.maxAge == 0) {
          latest.remove(cookie.name);
        } else {
          latest[cookie.name] = cookie.value;
        }
      }
      await storage.invokeMethod('write', {'origin': server, 'cookies': latest});
    }
    return response;
  }

  @override
  void close() => inner.close();
}
