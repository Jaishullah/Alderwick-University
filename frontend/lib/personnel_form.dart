import 'package:flutter/material.dart';
import 'api.dart';

class PersonnelForm extends StatefulWidget {
  const PersonnelForm(
      {super.key,
      required this.api,
      required this.operation,
      required this.people,
      required this.departments,
      this.units = const [],
      this.person,
      this.appointment});
  final CampusApi api;
  final String operation;
  final List<dynamic> people, departments, units;
  final Map? person, appointment;
  @override
  State<PersonnelForm> createState() => _PersonnelFormState();
}

class _PersonnelFormState extends State<PersonnelForm> {
  final form = GlobalKey<FormState>();
  final values = <String, String>{};
  String? error;
  bool busy = false;
  Widget field(String key, String label,
          {String initial = '', bool required = true}) =>
      TextFormField(
          initialValue: initial,
          decoration: InputDecoration(labelText: label),
          validator: (v) =>
              required && (v ?? '').trim().isEmpty ? 'Required' : null,
          onSaved: (v) => values[key] = v!.trim());
  Widget pick(String key, String label, List<dynamic> options) =>
      DropdownButtonFormField<String>(
          value: '',
          isExpanded: true,
          decoration: InputDecoration(labelText: label),
          items: [
            const DropdownMenuItem(value: '', child: Text('None')),
            for (final o in options)
              DropdownMenuItem(
                  value: o['id'].toString(), child: Text(o['name']))
          ],
          onChanged: (v) => values[key] = v ?? '');
  Future<void> save() async {
    if (!form.currentState!.validate()) return;
    form.currentState!.save();
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await widget.api.change({
        ...values,
        'operation': widget.operation,
        if (widget.person != null) 'person': widget.person!['id'].toString(),
        if (widget.appointment != null)
          'appointment': widget.appointment!['id'].toString()
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted)
        setState(() {
          busy = false;
          error = e.message;
        });
    }
  }

  @override
  Widget build(BuildContext context) {
    final op = widget.operation;
    return Scaffold(
        appBar: AppBar(
            title: Text({
          'create': 'Create staff profile',
          'assign': 'Assign appointment',
          'end': 'End appointment',
          'supervisor': 'Change supervisor',
          'expertise': 'Edit expertise'
        }[op]!)),
        body: Form(
            key: form,
            child: ListView(padding: const EdgeInsets.all(20), children: [
              if (widget.person != null)
                ListTile(
                    title: Text(widget.person!['name']),
                    subtitle: Text(widget.appointment?['title'] ?? '')),
              if (op == 'create') ...[
                field('name', 'Full name'),
                field('username', 'New account username'),
                field('employee_id', 'Employee ID')
              ],
              if (op == 'assign') ...[
                field('title', 'Appointment title'),
                pick('unit', 'Operational unit',widget.units),
                pick('department', 'Department', widget.departments),
                field('starts', 'Start date (YYYY-MM-DD)')
              ],
              if (op == 'end' || op == 'supervisor')
                field(
                    'date',
                    op == 'end'
                        ? 'Last day (YYYY-MM-DD)'
                        : 'Effective date (YYYY-MM-DD)'),
              if (op == 'assign' || op == 'supervisor')
                pick(
                    'supervisor',
                    'Supervisor',
                    widget.people
                        .where((p) => p['id'] != widget.person?['id'])
                        .toList()),
              if (op == 'assign' || op == 'supervisor')
                pick('supervisor_position','Specific reporting appointment (optional)',[
                  for(final p in widget.people.where((p)=>p['id']!=widget.person?['id']))
                    for(final a in p['appointments'])
                      {'id':a['id'],'name':"${p['name']} · ${a['title']}"}
                ]),
              if (op == 'expertise') ...[
                for (final key in [
                  'specializations',
                  'research',
                  'teaching',
                  'supervision'
                ])
                  field(
                      key,
                      {
                        'specializations': 'Specializations',
                        'research': 'Research interests',
                        'teaching': 'Qualified teaching subjects',
                        'supervision': 'Supervision areas'
                      }[key]!,
                      initial: widget.person![key],
                      required: false),
                SwitchListTile(
                    title: const Text('Available for supervision'),
                    value: (values['available'] ??
                            widget.person!['available'].toString()) ==
                        'true',
                    onChanged: (v) =>
                        setState(() => values['available'] = v.toString()))
              ],
              if (error != null) Text(error!),
              FilledButton(
                  onPressed: busy
                      ? null
                      : () {
                          if (op == 'expertise')
                            values.putIfAbsent('available',
                                () => widget.person!['available'].toString());
                          save();
                        },
                  child: const Text('Save'))
            ])));
  }
}
