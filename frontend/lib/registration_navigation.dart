import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import 'api.dart';
import 'explore.dart';
import 'portal.dart';
import 'registration_storage.dart'
    if (dart.library.html) 'registration_storage_web.dart' as storage;
import 'registration_view.dart';

class RegistrationLocation {
  const RegistrationLocation.home() : showsRegistration = false, section = null;
  const RegistrationLocation.registration() : showsRegistration = true, section = null;
  const RegistrationLocation.roster(int this.section) : showsRegistration = true;

  final bool showsRegistration;
  final int? section;

  Uri get uri => Uri(path: !showsRegistration
      ? '/'
      : section == null ? '/registration' : '/registration/sections/$section/roster');
}

class RegistrationRouteParser extends RouteInformationParser<RegistrationLocation> {
  const RegistrationRouteParser();

  @override
  Future<RegistrationLocation> parseRouteInformation(RouteInformation routeInformation) {
    final segments = routeInformation.uri.pathSegments;
    final RegistrationLocation location;
    if (segments case ['registration']) {
      location = const RegistrationLocation.registration();
    } else if (segments case ['registration', 'sections', final String id, 'roster']) {
      final section = int.tryParse(id);
      location = section != null && section > 0
          ? RegistrationLocation.roster(section)
          : const RegistrationLocation.registration();
    } else {
      location = const RegistrationLocation.home();
    }
    return SynchronousFuture(location);
  }

  @override
  RouteInformation restoreRouteInformation(RegistrationLocation configuration) =>
      RouteInformation(uri: configuration.uri);
}

class RegistrationNavigation extends RouterDelegate<RegistrationLocation>
    with ChangeNotifier, PopNavigatorRouterDelegateMixin<RegistrationLocation> {
  RegistrationNavigation(this.buildWorkspace);

  final WidgetBuilder buildWorkspace;
  @override
  final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();

  RegistrationLocation _location = const RegistrationLocation.home();
  RegistrationView _view = const RegistrationView();
  CampusApi? _api;
  String? _account;
  int _session = 0;
  bool _mayRegister = false;

  @override
  RegistrationLocation get currentConfiguration => _location;

  @override
  Future<void> setNewRoutePath(RegistrationLocation configuration) {
    _location = configuration;
    return SynchronousFuture(null);
  }

  void showSession(CampusApi api, WorkspaceData data) {
    final account = data.profile['username'] as String;
    final mayRegister = visibleService('enrolment', (data.profile['roles'] as List).cast<String>());
    if (_account == account && _api == api && _mayRegister == mayRegister) return;
    if (_account != account) {
      _session++;
      _view = _readView(account);
    }
    _account = account;
    _api = api;
    _mayRegister = mayRegister;
    notifyListeners();
  }

  void clearSession({bool preserveLocation = false}) {
    _session++;
    _api = null;
    _account = null;
    _mayRegister = false;
    _view = const RegistrationView();
    storage.writeRegistrationView(null);
    if (!preserveLocation) _location = const RegistrationLocation.home();
    navigatorKey.currentState?.popUntil((route) => route.isFirst);
    _reportReplacement();
  }

  void openRegistration(BuildContext context) => Router.navigate(context, () {
        _location = const RegistrationLocation.registration();
        notifyListeners();
      });

  RegistrationView _readView(String account) {
    final value = storage.readRegistrationView();
    if (value != null) {
      try {
        final decoded = jsonDecode(value);
        if (decoded case {'account': final String owner, 'view': final Map<String, dynamic> view}
            when account == owner) {
          return RegistrationView.fromJson(view);
        }
      } on FormatException {
        // Any malformed browser state is replaced with the default filters.
      }
      storage.writeRegistrationView(null);
    }
    return const RegistrationView();
  }

  void _saveView(RegistrationView view, int session) {
    if (_account == null || _session != session) return;
    _view = view;
    storage.writeRegistrationView(jsonEncode({'account': _account, 'view': view.toJson()}));
  }

  void _reportReplacement() {
    final context = navigatorKey.currentContext;
    if (context == null) {
      notifyListeners();
    } else {
      Router.neglect(context, notifyListeners);
    }
  }

  void _didRemovePage(Page<Object?> page) {
    if (page.name != _location.uri.path || !_location.showsRegistration) return;
    _location = _location.section == null
        ? const RegistrationLocation.home()
        : const RegistrationLocation.registration();
    _reportReplacement();
  }

  @override
  Widget build(BuildContext context) {
    final api = _api;
    final section = _location.section;
    final session = _session;
    return Navigator(
      key: navigatorKey,
      pages: [
        MaterialPage<void>(key: const ValueKey('workspace'), child: buildWorkspace(context)),
        if (api != null && _location.showsRegistration && _mayRegister)
          MaterialPage<void>(
            key: ValueKey(('registration', session)),
            name: '/registration',
            child: PortalPage(
              api: api,
              title: 'Course registration',
              module: 'enrolment',
              registrationView: _view,
              onRegistrationViewChanged: (view) => _saveView(view, session),
              onOpenRegistrationRoster: (context, id) => Router.navigate(context, () {
                _location = RegistrationLocation.roster(id);
                notifyListeners();
              }),
            ),
          ),
        if (api != null && section != null)
          MaterialPage<void>(
            key: ValueKey(('registration-roster', session, section)),
            name: _location.uri.path,
            child: Explore(api: api, title: 'Section roster', path: 'sections/$section/roster'),
          ),
      ],
      onDidRemovePage: _didRemovePage,
    );
  }
}
