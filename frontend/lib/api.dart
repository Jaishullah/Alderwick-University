import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import 'browser_transport.dart' if (dart.library.io) 'mobile_transport.dart'
    as transport;

class ApiError implements Exception {
  const ApiError(this.message, [this.status, this.code]);

  final String message;
  final int? status;
  final String? code;

  bool get sessionExpired => code == 'session_expired';
  bool get discarded => code == 'discarded';
  bool get outcomeUnknown => const {
        'request_timeout',
        'network_error',
        'server_unavailable',
        'invalid_response',
      }.contains(code);
}

class WorkspaceData {
  WorkspaceData(this.profile, this.metrics);
  final Map<String, dynamic> profile;
  final List<Map<String, dynamic>> metrics;
}

class CampusApi {
  CampusApi({
    http.Client? client,
    this.requestTimeout = const Duration(seconds: 10),
  }) : _client = client ?? transport.createClient();

  final http.Client _client;
  final Duration requestTimeout;
  String? _csrf;
  int _generation = 0;
  void Function()? onSessionExpired;

  void _newSessionGeneration() {
    _generation++;
    _csrf = null;
    transport.fenceSession(_client);
  }

  void _checkGeneration(int generation) {
    if (generation != _generation) {
      throw const ApiError('This request has ended.', null, 'discarded');
    }
  }

  Future<http.Response> _send(
    Future<http.Response> Function() request,
    Duration timeout,
  ) async {
    final generation = _generation;
    try {
      final response = await request().timeout(timeout);
      _checkGeneration(generation);
      return response;
    } on TimeoutException {
      _checkGeneration(generation);
      throw const ApiError(
          'The server took too long to respond. Try again.',
          null,
          'request_timeout');
    } on http.ClientException {
      _checkGeneration(generation);
      throw const ApiError('Cannot reach the university server. Try again.',
          null, 'network_error');
    }
  }

  Map<String, dynamic>? _decode(http.Response response) {
    try {
      final decoded = jsonDecode(utf8.decode(response.bodyBytes));
      return decoded is Map<String, dynamic> ? decoded : null;
    } on FormatException {
      return null;
    }
  }

  Never _responseError(http.Response response, Map<String, dynamic>? data,
      {required bool sessionRequired}) {
    final status = response.statusCode;
    final code = data?['code'];
    final detail = data?['detail'];
    if (sessionRequired && code == 'session_expired') {
      _newSessionGeneration();
      onSessionExpired?.call();
      throw ApiError('Your session expired. Sign in again.', status,
          'session_expired');
    }
    if (status >= 500) {
      throw ApiError('The university server is unavailable. Try again.',
          status, 'server_unavailable');
    }
    throw ApiError(
      detail is String ? detail : 'The request could not be completed.',
      status,
      code is String ? code : null,
    );
  }

  Future<Map<String, dynamic>> _request(
    String path, {
    Map<String, dynamic>? payload,
    Map<String, String>? query,
    bool sessionRequired = true,
    Duration? timeout,
  }) async {
    final generation = _generation;
    final response = await _send(() {
      final uri = transport.origin
          .resolve('/api/v1/$path/')
          .replace(queryParameters: query);
      if (payload == null) {
        return _client.get(uri, headers: {'Accept': 'application/json'});
      }
      return _client.post(
        uri,
        headers: {
          'Accept': 'application/json',
          'Content-Type': 'application/json',
          'X-CSRFToken': _csrf ?? '',
        },
        body: jsonEncode(payload),
      );
    }, timeout ?? requestTimeout);

    _checkGeneration(generation);
    if (response.statusCode == 204) return {};
    final data = _decode(response);
    if (response.statusCode >= 400) {
      _responseError(response, data, sessionRequired: sessionRequired);
    }
    if (data == null) {
      throw const ApiError(
          'The server returned an unexpected response.', null, 'invalid_response');
    }
    return data;
  }

  Future<Map<String, dynamic>> fetch(String path,
          [Map<String, String>? query]) =>
      _request(path, query: query);

  Future<Map<String, dynamic>> perform(
      String module, int id, String action, Map<String, String> values) async {
    final generation = _generation;
    await _refreshCsrf();
    _checkGeneration(generation);
    return _request('portal/$module',
        payload: {'id': id, 'operation': action, 'values': values});
  }

  Future<Uint8List> exportCsv(String route, Map<String, String> filters) async {
    final generation = _generation;
    final response = await _send(() {
      final uri = transport.origin.resolve(route).replace(queryParameters: filters);
      return _client.get(uri, headers: {'Accept': 'text/csv, application/json'});
    }, const Duration(seconds: 30));
    _checkGeneration(generation);
    if (response.statusCode >= 400) {
      _responseError(response, _decode(response), sessionRequired: true);
    }
    if (response.statusCode != 200 ||
        !(response.headers['content-type'] ?? '').startsWith('text/csv')) {
      throw ApiError('Export unavailable. Check your session and record access.',
          response.statusCode);
    }
    return response.bodyBytes;
  }

  Future<void> change(Map<String, String> fields) async {
    final generation = _generation;
    await _refreshCsrf();
    _checkGeneration(generation);
    await _request('personnel/change', payload: fields);
  }

  Future<void> _refreshCsrf() async {
    final generation = _generation;
    final result = await _request('csrf', sessionRequired: false);
    _checkGeneration(generation);
    _csrf = result['csrf_token'] as String;
  }

  Future<void> signIn(String username, String password) async {
    _newSessionGeneration();
    final generation = _generation;
    await _refreshCsrf();
    _checkGeneration(generation);
    final result = await _request(
      'sign-in',
      sessionRequired: false,
      timeout: const Duration(seconds: 20),
      payload: {'username': username, 'password': password},
    );
    _checkGeneration(generation);
    _csrf = result['csrf_token'] as String;
    transport.pendingSignOut = false;
  }

  Future<WorkspaceData> workspace() async {
    if (transport.pendingSignOut) {
      await signOut();
      throw const ApiError('Sign in to continue.', 403, 'session_expired');
    }
    final result = await _request('workspace');
    return WorkspaceData(
      result['profile'] as Map<String, dynamic>,
      (result['metrics'] as List).cast<Map<String, dynamic>>(),
    );
  }

  Future<void> signOut() async {
    _newSessionGeneration();
    transport.pendingSignOut = true;
    try {
      await _refreshCsrf();
      await _request('sign-out', payload: {});
      transport.pendingSignOut = false;
    } on ApiError catch (error) {
      if (!error.sessionExpired) rethrow;
      transport.pendingSignOut = false;
    } finally {
      _newSessionGeneration();
      await transport.clearLocalSession(_client);
    }
  }

  void close() {
    onSessionExpired = null;
    _newSessionGeneration();
    _client.close();
  }
}
