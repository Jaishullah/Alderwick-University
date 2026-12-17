import 'package:flutter/material.dart';
import 'api.dart';
import 'dart:convert';
import 'dart:math';
import 'explore.dart';
import 'file_input_web.dart' if (dart.library.io) 'file_input_native.dart';
import 'registration_confirmation.dart';
import 'registration_view.dart';

const portalServices = {
  'references': 'Reference requests',
  'expertise': 'Expertise approvals',
  'campus-services': 'Campus services',
  'exams': 'Examinations',
  'degree': 'Degree progress',
  'inbox': 'My inbox',
  'leave': 'Staff leave',
  'research': 'Postgraduate supervision',
  'admissions': 'Applications and offers',
  'enrolment': 'Course registration',
  'assessments': 'Marks and results',
  'requests': 'Student requests',
  'library': 'Library catalogue',
  'finance': 'Student accounts',
  'timetable': 'My timetable',
};

bool visibleService(String module, List<String> roles) {
  if (roles.contains('administrator')) return true;
  const access = {
    'leave': {'staff','hr'},
    'research': {'student','staff','registrar'},
    'enrolment': {'student', 'faculty', 'head', 'registrar', 'dean'},
    'assessments': {'student', 'faculty', 'registrar'},
    'requests': {'student', 'head', 'registrar'},
    'exams': {'student','registrar','faculty'},
    'degree': {'student','staff','registrar','adviser'},
    'finance': {'student', 'finance'},
    'timetable': {'student', 'faculty'},
  };
  return access[module]?.any(roles.contains) ?? true;
}

class PortalRecord {
  PortalRecord(Map<String, dynamic> json)
      : id = json['id'] as int,
        title = json['title'] as String,
        details = Map<String, String>.from(json['details']),
        canViewRoster = json['can_view_roster'] == true,
        actions =
            (json['actions'] as List).map((a) => PortalAction(a)).toList();
  final int id;
  final String title;
  final Map<String, String> details;
  final bool canViewRoster;
  final List<PortalAction> actions;
}

class PortalFilterOption {
  PortalFilterOption(Map<String, dynamic> json)
      : id = json['id'] as String,
        label = json['label'] as String;

  final String id, label;
}

class PortalRecordPage {
  PortalRecordPage(Map<String, dynamic> json)
      : number = json['page'] as int? ?? 1,
        hasPrevious =
            json['has_previous'] as bool? ?? ((json['page'] as int? ?? 1) > 1),
        hasNext = json['has_next'] == true,
        rows = (json['records'] as List)
            .cast<Map<String, dynamic>>()
            .map(PortalRecord.new)
            .toList(),
        campuses = _options(json, 'campuses'),
        terms = _options(json, 'terms');

  final int number;
  final bool hasPrevious, hasNext;
  final List<PortalRecord> rows;
  final List<PortalFilterOption> campuses, terms;

  static List<PortalFilterOption> _options(
      Map<String, dynamic> json, String key) {
    final filters = json['filters'] as Map<String, dynamic>?;
    return (filters?[key] as List? ?? const [])
        .cast<Map<String, dynamic>>()
        .map(PortalFilterOption.new)
        .toList();
  }
}

class PortalAction {
  PortalAction(Map<String, dynamic> json)
      : code = json['code'],
        label = json['label'],
        fields = Map<String, dynamic>.from(json['fields']);
  final String code, label;
  final Map<String, dynamic> fields;
}

class PortalPage extends StatefulWidget {
  const PortalPage(
      {super.key,
      required this.api,
      required this.module,
      required this.title,
      this.registrationView = const RegistrationView(),
      this.onRegistrationViewChanged,
      this.onOpenRegistrationRoster});
  final CampusApi api;
  final String module, title;
  final RegistrationView registrationView;
  final ValueChanged<RegistrationView>? onRegistrationViewChanged;
  final void Function(BuildContext, int)? onOpenRegistrationRoster;
  @override
  State<PortalPage> createState() => _PortalPageState();
}

class _PortalPageState extends State<PortalPage> {
  late Future<PortalRecordPage> records;
  final search = TextEditingController();
  final scroll = _PortalScrollController();
  bool saving = false;
  int requestedPage = 1;
  String query = '', campus = '', term = '';
  int? expandedSection;

  bool get registration => widget.module == 'enrolment';
  bool get paginated => registration || widget.module == 'library';

  @override
  void initState() {
    super.initState();
    if (registration) {
      final view = widget.registrationView;
      requestedPage = view.page;
      search.text = query = view.query;
      campus = view.campus;
      term = view.term;
      scroll.savedOffset = view.offset;
      expandedSection = view.expandedSection;
    }
    records = load();
  }

  @override
  void dispose() {
    search.dispose();
    scroll.dispose();
    super.dispose();
  }

  Future<PortalRecordPage> load() =>
      widget.api.fetch('portal/${widget.module}', {
        'q': query,
        if (paginated) 'page': '$requestedPage',
        if (campus.isNotEmpty) 'campus': campus,
        if (term.isNotEmpty) 'term': term,
      }).then(PortalRecordPage.new);

  void reload(
      {int? number, String? searchQuery, String? site, String? period}) {
    if (number != null) {
      if (scroll.hasClients) scroll.jumpTo(0);
      scroll.savedOffset = 0;
      expandedSection = null;
    }
    setState(() {
      requestedPage = number ?? requestedPage;
      query = searchQuery ?? query;
      campus = site ?? campus;
      term = period ?? term;
      records = load();
    });
    saveRegistrationView();
  }

  void saveRegistrationView() {
    if (!registration) return;
    if (scroll.hasClients) scroll.savedOffset = scroll.offset;
    widget.onRegistrationViewChanged?.call(RegistrationView(
      campus: campus,
      term: term,
      query: query,
      page: requestedPage,
      offset: scroll.savedOffset,
      expandedSection: expandedSection,
    ));
  }

  void submitSearch() {
    FocusScope.of(context).unfocus();
    reload(number: 1, searchQuery: search.text.trim());
  }

  void openRoster(PortalRecord record) {
    expandedSection = record.id;
    saveRegistrationView();
    final open = widget.onOpenRegistrationRoster;
    if (open != null) {
      open(context, record.id);
      return;
    }
    Navigator.push<void>(
      context,
      MaterialPageRoute(
        builder: (_) => Explore(
          api: widget.api,
          title: '${record.title} roster',
          path: 'sections/${record.id}/roster',
        ),
      ),
    );
  }

  Future<bool> confirmRegistration(
      PortalRecord record, PortalAction action, Map<String, String> values) async {
    final decision = await showDialog<Map<String, String>>(
      context: context,
      builder: (_) => RegistrationConfirmation(
        api: widget.api,
        sectionId: record.id,
        title: record.title,
        label: action.label,
        sources: action.code == 'swap'
            ? (action.fields['source'] as List).cast<Map<String, dynamic>>()
            : null,
      ),
    );
    if (decision == null) return false;
    values.addAll(decision);
    return true;
  }

  Future<Map<String, dynamic>?> _submitRegistration(
      PortalRecord record, PortalAction action, Map<String, String> values) async {
    final random = Random.secure();
    final bytes = List.generate(16, (_) => random.nextInt(256));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    final hex = bytes.map((byte) => byte.toRadixString(16).padLeft(2, '0')).join();
    final key = '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
        '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
    final request = {...values, 'operation_key': key};

    while (mounted) {
      try {
        return await widget.api.perform(widget.module, record.id, action.code, request);
      } on ApiError catch (error) {
        if (!error.outcomeUnknown) rethrow;
      }
      if (!mounted) return null;
      try {
        final outcome = await widget.api.fetch('portal/enrolment/operations/$key');
        if (outcome['state'] == 'committed') {
          return Map<String, dynamic>.from(outcome['result'] as Map);
        }
      } on ApiError catch (error) {
        if (!error.outcomeUnknown) rethrow;
      }
      if (!mounted) return null;
      final retry = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('Registration result pending'),
          content: const Text('The server did not confirm the change. Retry the same request or refresh registration later.'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('Close'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('Retry same request'),
            ),
          ],
        ),
      );
      if (retry != true) return null;
    }
    return null;
  }

  Future<void> act(PortalRecord record, PortalAction action) async {
    final form = GlobalKey<FormState>();
    final values = <String, String>{};
    if (action.fields.containsValue('@file')) {
      try {
        final file = await chooseTextFile();
        if (file == null || !mounted) return;
        values['filename'] = file.$1;
        values['file'] = base64Encode(file.$2);
      } catch (_) {
        if (mounted) ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Choose TXT (64 KiB), PDF, JPEG or PNG (1 MiB).')));
        return;
      }
    }
    if (!mounted) return;
    final preview = registration && (action.code == 'join' || action.code == 'swap');
    final confirmed = preview
        ? await confirmRegistration(record, action, values)
        : await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
              title: Text(action.label),
              content: SizedBox(
                  width: 400,
                  child: SingleChildScrollView(
                      child: Form(
                          key: form,
                          child:
                              Column(mainAxisSize: MainAxisSize.min, children: [
                            Text(record.title),
                            if (values.containsKey('filename')) Text(values['filename']!),
                            for (final entry in action.fields.entries.where((e) => e.value != '@file'))
                              Padding(
                                  padding: const EdgeInsets.only(top: 14),
                                  child: entry.value is List
                                      ? DropdownButtonFormField<String>(
                                          isExpanded: true,
                                          decoration: InputDecoration(
                                              labelText: entry.key),
                                          items: [
                                            for (final opt in entry.value)
                                              DropdownMenuItem(
                                                  value: opt['id'] as String,
                                                  child: Text(opt['label'],
                                                      overflow: TextOverflow
                                                          .ellipsis))
                                          ],
                                          onChanged: (v) {
                                            if (v != null)
                                              values[entry.key] = v;
                                          },
                                          validator: (v) => v == null
                                              ? 'Choose an option'
                                              : null)
                                      : TextFormField(
                                          decoration: InputDecoration(
                                              labelText: entry.value),
                                          maxLength: 500,
                                          onChanged: (v) =>
                                              values[entry.key] = v.trim(),
                                          validator: (v) =>
                                              v == null || v.trim().isEmpty
                                                  ? 'Required'
                                                  : null)),
                          ])))),
              actions: [
                TextButton(
                    onPressed: () => Navigator.pop(context, false),
                    child: const Text('Cancel')),
                FilledButton(
                    onPressed: () {
                      if (form.currentState!.validate())
                        Navigator.pop(context, true);
                    },
                    child: Text(action.label))
              ],
            ));
    if (confirmed != true || !mounted) return;
    setState(() => saving = true);
    try {
      final result = registration
          ? await _submitRegistration(record, action, values)
          : await widget.api.perform(widget.module, record.id, action.code, values);
      if (!mounted || result == null) return;
      if(result['binary'] is String) {
        try {
          await saveDocument(result['title'] as String,result['mime'] as String,base64Decode(result['binary'] as String));
        } catch (_) {
          if(mounted) ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content:Text('Unable to save document.')));
        }
        return;
      }
      if (result['text'] is String) {
        await showDialog<void>(context: context, builder: (context) => AlertDialog(
          title: Text(result['title'] as String),
          content: SingleChildScrollView(child: SelectableText(result['text'] as String)),
          actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Close'))],
        ));
        return;
      }
      final message = result['message'] as String? ?? 'Update saved.';
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(message)));
      reload();
    } on ApiError catch (e) {
      if (mounted && !e.sessionExpired && !e.discarded)
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  Widget filter(
    String label,
    List<PortalFilterOption> options,
    String value,
    ValueChanged<String> onChanged,
  ) =>
      DropdownButtonFormField<String>(
        isExpanded: true,
        value: options.any((option) => option.id == value) ? value : '',
        decoration: InputDecoration(labelText: label),
        items: [
          DropdownMenuItem(
              value: '', child: Text('All ${label.toLowerCase()}')),
          for (final option in options)
            DropdownMenuItem(
              value: option.id,
              child: Text(option.label, overflow: TextOverflow.ellipsis),
            ),
        ],
        onChanged: (selection) {
          if (selection != null && selection != value) onChanged(selection);
        },
      );

  Widget registrationFilters(PortalRecordPage result) => Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        child: Row(children: [
          Expanded(
              child: filter('Campuses', result.campuses, campus,
                  (id) => reload(number: 1, site: id))),
          const SizedBox(width: 12),
          Expanded(
              child: filter('Terms', result.terms, term,
                  (id) => reload(number: 1, period: id))),
        ]),
      );

  Widget pageControls(PortalRecordPage result) => Wrap(
        alignment: WrapAlignment.center,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          TextButton(
            onPressed: result.hasPrevious
                ? () => reload(number: result.number - 1)
                : null,
            child: const Text('Previous page'),
          ),
          Semantics(liveRegion: true, child: Text('Page ${result.number}')),
          TextButton(
            onPressed:
                result.hasNext ? () => reload(number: result.number + 1) : null,
            child: const Text('Next page'),
          ),
        ],
      );

  Widget recordTile(PortalRecord record) => Card(
        child: ExpansionTile(
          key: PageStorageKey('${widget.module}/${record.id}'),
          initiallyExpanded: expandedSection == record.id,
          title: Text(record.title),
          subtitle: record.details.isEmpty
              ? null
              : Text(record.details.values.take(2).join(' · ')),
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          childrenPadding: const EdgeInsets.all(16),
          children: [
            for (final detail in record.details.entries)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Text('${detail.key}: ${detail.value}'),
              ),
            Wrap(spacing: 8, runSpacing: 8, children: [
              if (registration && record.canViewRoster)
                OutlinedButton(
                  onPressed: () => openRoster(record),
                  child: const Text('View roster'),
                ),
              for (final action in record.actions)
                OutlinedButton(
                  onPressed: saving ? null : () => act(record, action),
                  child: Text(action.label),
                ),
            ]),
          ],
        ),
      );

  Widget resultBody(AsyncSnapshot<PortalRecordPage> snapshot) {
    if (snapshot.connectionState != ConnectionState.done) {
      return const Center(child: CircularProgressIndicator());
    }
    if (snapshot.hasError) {
      final error = snapshot.error;
      return Column(children: [
        Semantics(
          liveRegion: true,
          child: Text(
              error is ApiError ? error.message : 'Unable to load records.'),
        ),
        TextButton(onPressed: reload, child: const Text('Retry')),
      ]);
    }
    final result = snapshot.data!;
    return Column(children: [
      Expanded(
        child: result.rows.isEmpty
            ? const Center(child: Text('No matching records in your scope.'))
            : NotificationListener<ScrollEndNotification>(
                onNotification: (_) {
                  saveRegistrationView();
                  return false;
                },
                child: ListView.builder(
                  controller: scroll,
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                  itemCount: result.rows.length,
                  itemBuilder: (context, index) => recordTile(result.rows[index]),
                ),
              ),
      ),
      if (paginated) pageControls(result),
    ]);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(widget.title)),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 900),
              child: FutureBuilder<PortalRecordPage>(
                future: records,
                builder: (context, snapshot) => Column(children: [
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: TextField(
                      controller: search,
                      textInputAction: TextInputAction.search,
                      onSubmitted: (_) => submitSearch(),
                      decoration: InputDecoration(
                        labelText: 'Search ${widget.title.toLowerCase()}',
                        suffixIcon: IconButton(
                          tooltip: 'Search',
                          icon: const Icon(Icons.search),
                          onPressed: submitSearch,
                        ),
                      ),
                    ),
                  ),
                  if (registration && snapshot.hasData)
                    registrationFilters(snapshot.data!),
                  Expanded(child: resultBody(snapshot)),
                ]),
              ),
            ),
          ),
        ),
      );
}

class _PortalScrollController extends ScrollController {
  _PortalScrollController() : super(keepScrollOffset: false);

  double savedOffset = 0;

  @override
  double get initialScrollOffset => savedOffset;
}
