import 'package:flutter/material.dart';

import 'api.dart';
import 'explore.dart';
import 'portal.dart';
import 'registration_navigation.dart';

const navy = Color(0xff101d32);
const gold = Color(0xffe9bb75);
const background = Color(0xfff5f7fa);

void main() => runApp(const Alderwick());

class Alderwick extends StatefulWidget {
  const Alderwick({super.key, this.api});
  final CampusApi? api;

  @override
  State<Alderwick> createState() => _AlderwickState();
}

class _AlderwickState extends State<Alderwick> {
  late final RegistrationNavigation _navigation = RegistrationNavigation(
      (_) => Workspace(api: widget.api, navigation: _navigation));

  @override
  void dispose() {
    _navigation.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp.router(
        title: 'Alderwick University',
        debugShowCheckedModeBanner: false,
        theme: ThemeData(
          useMaterial3: true,
          colorScheme: ColorScheme.fromSeed(seedColor: navy),
          scaffoldBackgroundColor: background,
          inputDecorationTheme: const InputDecorationTheme(
            border: OutlineInputBorder(),
          ),
        ),
        routerDelegate: _navigation,
        routeInformationParser: const RegistrationRouteParser(),
      );
}

class Workspace extends StatefulWidget {
  const Workspace({super.key, this.api, this.navigation});
  final CampusApi? api;
  final RegistrationNavigation? navigation;


  @override
  State<Workspace> createState() => _WorkspaceState();
}

class _WorkspaceState extends State<Workspace> {
  late final _api = widget.api ?? CampusApi();
  final _form = GlobalKey<FormState>();
  final _user = TextEditingController();
  final _password = TextEditingController();

  WorkspaceData? _data;
  String? roleContext;
  String? _error;
  bool _busy = true;
  bool _checkSession = true;
  bool _hasKnownSession = false;
  bool _signingOut = false;
  int _accountRevision = 0;

  @override
  void initState() {
    super.initState();
    _api.onSessionExpired = _sessionExpired;
    _restore();
  }

  @override
  void dispose() {
    _user.dispose();
    _password.dispose();
    _api.close();
    super.dispose();
  }

  Future<void> _restore() async {
    final revision = _accountRevision;
    try {
      final result = await _api.workspace();
      if (!mounted || revision != _accountRevision) return;
      setState(() {
        if (_data?.profile['username'] != result.profile['username']) {
          roleContext = null;
        }
        _data = result;
        _checkSession = false;
        _hasKnownSession = true;
      });
      widget.navigation?.showSession(_api, result);
    } on ApiError catch (error) {
      if (!mounted || revision != _accountRevision || error.discarded) return;
      if (error.sessionExpired) {
        _sessionExpired();
        return;
      }
      setState(() {
        _checkSession = _data == null;
        _error = error.message;
      });
    } finally {
      if (mounted && revision == _accountRevision) setState(() => _busy = false);
    }
  }

  Future<void> _signIn() async {
    if (_busy || !(_form.currentState?.validate() ?? false)) return;
    final revision = _accountRevision;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await _api.signIn(_user.text, _password.text);
      if (!mounted || revision != _accountRevision) return;
      _user.clear();
      _password.clear();
      await _restore();
    } on ApiError catch (error) {
      if (!mounted || revision != _accountRevision || error.discarded) return;
      setState(() {
        _error = error.message;
        _busy = false;
      });
    }
  }

  void _clearAccount({bool preserveLocation = false, String? notice}) {
    _accountRevision++;
    setState(() {
      _user.clear();
      _password.clear();
      _data = null;
      roleContext = null;
      _checkSession = false;
      _busy = _signingOut;
      _error = notice;
    });
    final navigation = widget.navigation;
    if (navigation != null) {
      navigation.clearSession(preserveLocation: preserveLocation);
    } else {
      Navigator.maybeOf(context)?.popUntil((route) => route.isFirst);
    }
  }

  void _sessionExpired() {
    if (!mounted || _signingOut) return;
    _clearAccount(
      preserveLocation: !_hasKnownSession,
      notice: _hasKnownSession ? 'Your session expired. Sign in again.' : null,
    );
  }

  Future<void> _signOut() async {
    _signingOut = true;
    _clearAccount();
    try {
      await _api.signOut();
    } on ApiError catch (error) {
      if (mounted && !error.sessionExpired && !error.discarded) {
        setState(() => _error = 'Sign-out could not be confirmed. ${error.message}');
      }
    } finally {
      _signingOut = false;
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _notice() => _error == null
      ? const SizedBox.shrink()
      : Padding(
          padding: const EdgeInsets.symmetric(vertical: 12),
          child: Semantics(
            liveRegion: true,
            child: Text(_error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ),
        );

  Widget _signInForm() => Form(
        key: _form,
        child: AutofillGroup(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('Sign in',
                  style: Theme.of(context).textTheme.headlineMedium),
              const SizedBox(height: 8),
              const Text('Access your university workspace.'),
              const SizedBox(height: 24),
              TextFormField(
                controller: _user,
                enabled: !_busy,
                decoration: const InputDecoration(labelText: 'Username'),
                autofillHints: const [AutofillHints.username],
                textInputAction: TextInputAction.next,
                validator: (value) => value == null || value.trim().isEmpty
                    ? 'Enter your username.'
                    : null,
              ),
              const SizedBox(height: 16),
              TextFormField(
                controller: _password,
                enabled: !_busy,
                decoration: const InputDecoration(labelText: 'Password'),
                autofillHints: const [AutofillHints.password],
                obscureText: true,
                onFieldSubmitted: (_) => _signIn(),
                validator: (value) => value == null || value.isEmpty
                    ? 'Enter your password.'
                    : null,
              ),
              _notice(),
              const SizedBox(height: 16),
              FilledButton(
                onPressed: _busy ? null : _signIn,
                child: Text(_busy ? 'Signing in…' : 'Sign in'),
              ),
            ],
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final data = _data;
    return Scaffold(
      appBar: AppBar(
        backgroundColor: navy,
        foregroundColor: Colors.white,
        title: const Row(children: [
          Icon(Icons.account_balance_outlined, color: gold),
          SizedBox(width: 10),
          Flexible(
              child: Text('Alderwick University',
                  overflow: TextOverflow.ellipsis)),
        ]),
        actions: [
          if (data != null)
            TextButton(
              onPressed: _busy ? null : _signOut,
              style: TextButton.styleFrom(foregroundColor: Colors.white),
              child: Text(_busy ? 'Signing out…' : 'Sign out'),
            ),
          const SizedBox(width: 12),
        ],
      ),
      body: LayoutBuilder(builder: (context, size) {
        final wide = size.maxWidth >= 760;
        return SingleChildScrollView(
          padding: EdgeInsets.all(wide ? 36 : 16),
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 1080),
              child: data != null
                  ? _dashboard(data, wide)
                  : _checkSession
                      ? Center(
                          child: _busy
                              ? const CircularProgressIndicator(
                                  semanticsLabel: 'Checking session')
                              : Column(children: [
                                  _notice(),
                                  FilledButton(
                                      onPressed: () {
                                        setState(() {
                                          _busy = true;
                                          _error = null;
                                        });
                                        _restore();
                                      },
                                      child: const Text('Retry')),
                                ]))
                      : _welcome(wide),
            ),
          ),
        );
      }),
    );
  }

  Widget _welcome(bool wide) {
    final form = Card(
      margin: EdgeInsets.zero,
      child: Padding(padding: const EdgeInsets.all(24), child: _signInForm()),
    );
    if (wide) {
      return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Expanded(child: CampusBanner()),
        const SizedBox(width: 24),
        SizedBox(width: 360, child: form),
      ]);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const CampusBanner(),
      const SizedBox(height: 16),
      form,
    ]);
  }

  Widget _dashboard(WorkspaceData data, bool wide) {
    final assigned=(data.profile['roles'] as List).cast<String>();
    final roles = assigned.join(' · ');
    final active=assigned.contains(roleContext)?roleContext:null;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      CampusBanner(subtitle: '${data.profile['display_name']} · $roles'),
      if(assigned.length>1) DropdownButtonFormField<String>(
        value:active??'',decoration:const InputDecoration(labelText:'Service navigation context'),
        items:[const DropdownMenuItem(value:'',child:Text('All assigned roles')),for(final r in assigned)DropdownMenuItem(value:r,child:Text(r))],
        onChanged:(v)=>setState(()=>roleContext=v),
      ),
      _notice(),
      const SizedBox(height: 20),
      Text('University services',
          style: Theme.of(context).textTheme.headlineSmall),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final service in portalServices.entries.where((e) =>
            visibleService(
                e.key, active==null?assigned:[active])))
          FilledButton.tonal(
              onPressed: () async {
                if (service.key == 'enrolment' && widget.navigation != null) {
                  widget.navigation!.openRegistration(context);
                  return;
                }
                await Navigator.push(
                    context,
                    MaterialPageRoute(
                        builder: (_) => PortalPage(
                            api: _api,
                            module: service.key,
                            title: service.value)));
                if (mounted) await _restore();
              },
              child: Text(service.value)),
      ]),
      const SizedBox(height: 20),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final module in {
          'Staff directory': 'directory',
          'My duties': 'duties',
          'Specialist search': 'directory',
          'Organization chart': 'directory',
          'Department reports': 'reports'
        }.entries)
          OutlinedButton(
              onPressed: () => Navigator.push(
                  context,
                  MaterialPageRoute(
                      builder: (_) => Explore(
                          api: _api, title: module.key, path: module.value))),
              child: Text(module.key))
      ]),
      const SizedBox(height: 16),
      Text('Your dashboard', style: Theme.of(context).textTheme.headlineSmall),
      const SizedBox(height: 12),
      LayoutBuilder(builder: (context, box) {
        final columns = wide
            ? 3
            : box.maxWidth >= 390
                ? 2
                : 1;
        final cardWidth = (box.maxWidth - (columns - 1) * 12) / columns;
        return Wrap(spacing: 12, runSpacing: 12, children: [
          for (final item in data.metrics)
            SizedBox(
              width: cardWidth,
              child: Card(
                margin: EdgeInsets.zero,
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('${item['label']}'),
                        const SizedBox(height: 6),
                        Text('${item['value']}',
                            style: Theme.of(context).textTheme.headlineMedium),
                      ]),
                ),
              ),
            ),
        ]);
      }),
    ]);
  }
}

class CampusBanner extends StatelessWidget {
  const CampusBanner(
      {super.key, this.subtitle = 'Academic records and campus services'});

  final String subtitle;

  @override
  Widget build(BuildContext context) => Container(
        constraints: const BoxConstraints(minHeight: 190),
        padding: const EdgeInsets.all(24),
        decoration: BoxDecoration(
          color: navy,
          borderRadius: BorderRadius.circular(14),
          image: const DecorationImage(
            image: AssetImage('assets/campus.webp'),
            fit: BoxFit.cover,
            colorFilter: ColorFilter.mode(Color(0xc9101d32), BlendMode.srcOver),
          ),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('ALDERWICK UNIVERSITY',
              style: TextStyle(color: gold, letterSpacing: 1.7)),
          const SizedBox(height: 14),
          const Text('Campus Operations',
              style: TextStyle(
                  color: Colors.white, fontSize: 32, fontFamily: 'Georgia')),
          const SizedBox(height: 8),
          Text(subtitle, style: const TextStyle(color: Colors.white)),
        ]),
      );
}
