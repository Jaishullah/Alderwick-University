import 'package:flutter/material.dart';
import 'api.dart';

import 'file_input_web.dart' if (dart.library.io) 'file_input_native.dart';
import 'personnel_form.dart';

typedef Record = Map<String, dynamic>;

class Explore extends StatefulWidget {
  const Explore(
      {super.key, required this.api, required this.title, required this.path,this.rosterFilters=const {}});
  final CampusApi api;
  final String title, path;
  final Map<String,String> rosterFilters;
  @override
  State<Explore> createState() => _ExploreState();
}

class _ExploreState extends State<Explore> {
  late Future<Record> response;
  String query = '', term = '', campus = '';
  final directoryFilters = <String, String>{};
  bool history = false, available = false;
  String faculty='', department='', cohort='', classYear='', academicYear='';
  String programme = '',
      kind = '',
      from = '',
      through = '',
      specialty = 'All fields';
  late Record current;
  Future<void> edit(String op, [Record? person, Record? appointment]) async {
    final changed = await Navigator.push<bool>(
        context,
        MaterialPageRoute(
            builder: (_) => PersonnelForm(
                api: widget.api,
                operation: op,
                people: current['people'],
                departments: current['departments'],
                units: current['units'] ?? [],
                person: person,
                appointment: appointment)));
    if (changed == true && mounted) setState(load);
  }

  @override
  void initState() {
    super.initState();
    load();
  }

  void load() {
    response = widget.api.fetch(widget.path, {
      ...widget.rosterFilters,
      if(faculty.isNotEmpty) 'faculty':faculty, if(department.isNotEmpty) 'department':department,
      if(cohort.isNotEmpty) 'cohort':cohort, if(classYear.isNotEmpty) 'class_year':classYear, if(academicYear.isNotEmpty) 'year':academicYear,
      if (history) 'history': '1',
      if (kind.isNotEmpty) 'kind': kind,
      if (programme.isNotEmpty) 'programme': programme,
      if (from.isNotEmpty) 'from': from,
      if (through.isNotEmpty) 'to': through,
      if (term.isNotEmpty) 'term': term,
      if (campus.isNotEmpty) 'campus': campus
    });
  }

  List<Record> records(dynamic values) => (values as List).cast<Record>();
  Future<void> saveCsv(String route,Map<String,String> filters,String filename) async {
    try {
      final bytes=await widget.api.exportCsv(route,filters);
      if(mounted) await saveDocument(filename,'text/csv',bytes);
    } catch(error) {
      if(mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text(error is ApiError ? error.message : 'Could not save this CSV.')));
    }
  }

  Widget person(Record p) {
    final appointments = records(p['appointments']);
    return ExpansionTile(
        title: Text(p['name']),
        subtitle: Text(appointments.map((a) => a['title']).join(' · ')),
        children: [
          for (final a in appointments)
            ListTile(
                title: Text(a['title']),
                trailing: current['manage'] == true
                    ? PopupMenuButton<String>(
                        onSelected: (op) => edit(op, p, a),
                        itemBuilder: (_) => const [
                              PopupMenuItem(
                                  value: 'supervisor',
                                  child: Text('Change supervisor')),
                              PopupMenuItem(
                                  value: 'end', child: Text('End appointment'))
                            ])
                    : null,
                subtitle: Text([
                  a['starts'],
                  a['ends'] ?? 'Present',
                  a['department'],
                  a['faculty'],
                  a['campus']
                ].where((v) => v != '').join(' · '))),
          for (final key in [
            'expertise',
            'specializations',
            'research',
            'teaching',
            'qualifications',
            'supervision',
            'languages',
            'office_hours'
          ])
            if (p[key] != '')
              ListTile(
                  title: Text(key.replaceAll('_', ' ')),
                  subtitle: Text(p[key])),
          if (current['manage'] == true)
            Wrap(children: [
              TextButton(
                  onPressed: () => edit('assign', p),
                  child: const Text('Assign appointment')),
              TextButton(
                  onPressed: () => edit('expertise', p),
                  child: const Text('Edit expertise'))
            ]),
          ListTile(
              title: Text(p['available']
                  ? 'Available for supervision'
                  : 'Unavailable for supervision'))
        ]);
  }

  Widget tree(Record p, List<Record> people, Set<int> branch) {
    final id = p['id'] as int;
    final reports = people.where((r) =>
        !branch.contains(r['id']) &&
        r['id'] != id &&
        records(r['appointments']).any((a) => a['supervisor'] == id));
    return ExpansionTile(
        title: Text(p['name']),
        subtitle:
            Text(records(p['appointments']).map((a) => a['title']).join(' · ')),
        children: [
          if (reports.isEmpty) const ListTile(title: Text('No direct reports')),
          for (final r in reports)
            Padding(
                padding: const EdgeInsets.only(left: 12),
                child: tree(r, people, {...branch, id}))
        ]);
  }

  Widget filter(String label, List<Record> values, String value,
          ValueChanged<String> update) =>
      DropdownButtonFormField<String>(
          decoration: InputDecoration(labelText: label),
          value: values.any((r)=>r['id'].toString()==value)?value:'',
          items: [
            DropdownMenuItem(
                value: '',
                child: Text(label == 'Term' ? 'Latest term' : 'All')),
            for (final item in values)
              DropdownMenuItem(
                  value: item['id'].toString(), child: Text(item['name']))
          ],
          onChanged: (v) => setState(() {
                update(v ?? '');
                load();
              }));
  List<Widget> content(Record data) {
    current = data;
    if (data.containsKey('duties'))
      return [
        if (records(data['duties']).isEmpty)
          const ListTile(title: Text('No assigned duties')),
        for (final d in records(data['duties']))
          ListTile(
              title: Text(d['name']),
              subtitle: Text(
                  "${d['staff__name'] ?? ''} · ${d['location']} · ${d['campus__name']}\n${d['starts']} – ${d['ends']}"))
      ];
    if (data.containsKey('people')) {
      final people = records(data['people']);
      if (widget.title == 'Organization chart') {
        final ids = people.map((r) => r['id']).toSet();
        return [
          for (final p in people.where((r) => !records(r['appointments'])
              .any((a) => ids.contains(a['supervisor']))))
            tree(p, people, {})
        ];
      }
      final visible = people.where((p) =>
          (directoryFilters.isEmpty ||
              records(p['appointments']).any((a) => directoryFilters.entries
                  .every((f) => a[f.key] == f.value))) &&
          (!available || p['available'] == true) &&
          (specialty != 'All fields'
              ? p[specialty]
                  .toString()
                  .toLowerCase()
                  .contains(query.toLowerCase())
              : [
                  p['name'],
                  p['research'],
                  p['specializations'],
                  p['teaching'],
                  p['expertise'],
                  p['supervision'],
                  ...records(p['appointments']).expand((a) =>
                      [a['title'], a['department'], a['faculty'], a['campus']])
                ].join(' ').toLowerCase().contains(query.toLowerCase())));
      return [
        if (data['manage'] == true) ...[
          OutlinedButton(
              onPressed: () => edit('create'),
              child: const Text('Create staff profile')),
          SwitchListTile(
              title: const Text('Include appointment history'),
              value: history,
              onChanged: (v) => setState(() {
                    history = v;
                    load();
                  }))
        ],
        ExpansionTile(title: const Text('Directory filters'), children: [
          for (final field in ['campus', 'faculty', 'department', 'title'])
            DropdownButtonFormField<String>(
                isExpanded: true,
                decoration: InputDecoration(labelText: field),
                value: directoryFilters[field] ?? '',
                items: [
                  const DropdownMenuItem(value: '', child: Text('All')),
                  for (final v
                      in people
                          .expand((p) => records(p['appointments']))
                          .map((a) => a[field] as String)
                          .where((v) => v.isNotEmpty)
                          .toSet()
                          .toList()
                        ..sort())
                    DropdownMenuItem(value: v, child: Text(v))
                ],
                onChanged: (v) => setState(() {
                      if (v == null || v.isEmpty) {
                        directoryFilters.remove(field);
                      } else {
                        directoryFilters[field] = v;
                      }
                    }))
        ]),
        if (widget.title == 'Specialist search') ...[
          DropdownButton<String>(
              value: specialty,
              items: [
                for (final key in [
                  'All fields',
                  'specializations',
                  'research',
                  'teaching',
                  'supervision'
                ])
                  DropdownMenuItem(value: key, child: Text(key))
              ],
              onChanged: (v) => setState(() => specialty = v!)),
          SwitchListTile(
              title: const Text('Available for supervision'),
              value: available,
              onChanged: (v) => setState(() => available = v))
        ],
        TextField(
            decoration: const InputDecoration(
                labelText: 'Search name, specialty, title or department'),
            onChanged: (v) => setState(() => query = v)),
        if (visible.isEmpty) const ListTile(title: Text('No matching staff')),
        ...visible.map(person)
      ];
    }
    if (data.containsKey('rows')) {
      final rows = records(data['rows']);
      return [
          OutlinedButton(
              onPressed: () => saveCsv('/api/v1/${widget.path}/', {...widget.rosterFilters,'export':'csv'},'section-roster.csv'),
              child: const Text('Export roster CSV')),
        if (rows.isEmpty)
          const ListTile(title: Text('No enrolments in this section')),
        for (final r in rows)
          ListTile(
              title: Text(r['student__name']),
              subtitle:
                  Text("${r['student__institutional_id']} · ${r['status']}"))
      ];
    }
    return [
        OutlinedButton(onPressed: () => saveCsv('/api/v1/reports/',{'export':'csv',
          'term':term,'campus':campus,'programme':programme,'kind':kind,'from':from,'to':through,'faculty':faculty,'department':department,'year':academicYear,'class_year':classYear,'cohort':cohort,
        },'department-totals.csv'), child: const Text('Export department totals CSV')),
      filter('Term', records(data['terms']), term, (v) => term = v),
      const SizedBox(height: 12),
      filter('Campus', records(data['campuses']), campus, (v) => campus = v),
      if(data['faculties']!=null) filter('Faculty',records(data['faculties']),faculty,(v){faculty=v;department='';}),
      if(data['department_choices']!=null) filter('Department',records(data['department_choices']),department,(v)=>department=v),
      for(final key in ['Academic year','Entry cohort','Class year'])
        TextFormField(decoration:InputDecoration(labelText:key),textInputAction:TextInputAction.search,
          onFieldSubmitted:(v)=>setState((){if(key=='Academic year'){academicYear=v.trim();}else if(key=='Entry cohort'){cohort=v.trim();}else{classYear=v.trim();}load();})),
      const Text('Meeting dates filter meetings. Cohort and class year filter student counts and roster rows. Seats available use all active enrolments.'),
      filter('Programme', records(data['programmes']), programme,
          (v) => programme = v),
      filter(
          'Section type',
          [
            for (final k in ['Lecture', 'Lab', 'Tutorial']) {'id': k, 'name': k}
          ],
          kind,
          (v) => kind = v),
      OutlinedButton(
          onPressed: () async {
            final r = await showDateRangePicker(
                context: context,
                firstDate: DateTime(2000),
                lastDate: DateTime(2100));
            if (r != null && mounted)
              setState(() {
                from = r.start.toIso8601String().split('T').first;
                through = r.end.toIso8601String().split('T').first;
                load();
              });
          },
          child:
              Text(from.isEmpty ? 'Filter meeting dates' : '$from – $through')),
      ListTile(
          title: const Text('University totals in your scope'),
          subtitle: Text(
              "${data['total']} sections · ${data['unique']} unique enrolled students")),
      ...hierarchy(records(data['departments']), records(data['sections'])),
      if (records(data['departments']).isEmpty)
        for (final section in records(data['sections'])) sectionTile(section)
    ];
  }

  Widget sectionTile(Record s) => ListTile(
      title: Text(s['name']),
      subtitle: Text(
          "${s['kind']} · ${s['instructor']} (${s['workload']} assigned sections)\n${s['enrolled']}/${s['capacity']} enrolled · ${s['seats']} available · ${s['waiting']} waiting · ${s['dropped']} dropped"),
      onTap: () => Navigator.push(
          context,
          MaterialPageRoute(
              builder: (_) => Explore(
                  api: widget.api,
                  title: s['name'],
                  rosterFilters:{'cohort':cohort,'class_year':classYear},
                  path: "sections/${s['id']}/roster"))));
  List<Widget> hierarchy(List<Record> depts, List<Record> sections) {
    return [
      for (final site in depts.map((d) => d['Campus']).toSet())
        ExpansionTile(title: Text(site), children: [
          for (final faculty in depts
              .where((d) => d['Campus'] == site)
              .map((d) => d['Faculty'])
              .toSet())
            ExpansionTile(title: Text(faculty), children: [
              for (final d in depts
                  .where((d) => d['Campus'] == site && d['Faculty'] == faculty))
                ExpansionTile(title: Text(d['Department']), children: [
                  for (final e in d.entries.skip(3))
                    ListTile(title: Text(e.key), trailing: Text(e.value)),
                  ...programmeTiles(sections
                      .where((s) =>
                          s['campus'] == site &&
                          (s['department'] == d['Department'] ||
                              s['partners'].contains(d['Department'])))
                      .toList())
                ])
            ])
        ])
    ];
  }

  List<Widget> programmeTiles(List<Record> sections) {
    List<dynamic> names(Record s) =>
        s['programmes'].isEmpty ? ['Programme unassigned'] : s['programmes'];
    return [
      for (final p in sections.expand(names).toSet())
        ExpansionTile(title: Text(p), children: [
          for (final s in sections.where((s) => names(s).contains(p)))
            sectionTile(s)
        ])
    ];
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      body: FutureBuilder<Record>(
          future: response,
          builder: (context, snap) {
            if (snap.hasError)
              return Center(
                  child: Column(mainAxisSize: MainAxisSize.min, children: [
                Text(snap.error is ApiError
                    ? (snap.error as ApiError).message
                    : 'Unable to load this page.'),
                TextButton(
                    onPressed: () => setState(load), child: const Text('Retry'))
              ]));
            if (!snap.hasData)
              return const Center(child: CircularProgressIndicator());
            return ListView(
                padding: const EdgeInsets.all(16),
                children: content(snap.data!));
          }));
}
