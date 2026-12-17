import 'package:flutter/material.dart';

import 'api.dart';

class _SeatPreview {
  _SeatPreview(Map<String, dynamic> json)
      : capacity = json['capacity'] as int,
        enrolled = json['enrolled'] as int,
        physicallyEmpty = json['physically_empty'] as int,
        availableToYou = json['available_to_you'] as int,
        yourStatus = json['your_status'] as String,
        outcome = json['outcome'] as String,
        reason = json['reason'] as String,
        nextAction = json['next_action'] as String,
        reservation = json['reservation'] as Map<String, dynamic>?;

  final int capacity, enrolled, physicallyEmpty, availableToYou;
  final String yourStatus, outcome, reason, nextAction;
  final Map<String, dynamic>? reservation;
}

class RegistrationConfirmation extends StatefulWidget {
  const RegistrationConfirmation({
    super.key,
    required this.api,
    required this.sectionId,
    required this.title,
    required this.label,
    this.sources,
  });

  final CampusApi api;
  final int sectionId;
  final String title, label;
  final List<Map<String, dynamic>>? sources;

  @override
  State<RegistrationConfirmation> createState() =>
      _RegistrationConfirmationState();
}

class _RegistrationConfirmationState extends State<RegistrationConfirmation> {
  String? source;
  Future<_SeatPreview>? preview;

  bool get swap => widget.sources != null;

  @override
  void initState() {
    super.initState();
    if (!swap) preview = load();
  }

  Future<_SeatPreview> load() => widget.api.fetch(
        'portal/enrolment/${widget.sectionId}/availability',
        {if (source != null) 'source': source!},
      ).then(_SeatPreview.new);

  List<Widget> facts(_SeatPreview result) {
    final reservation = result.reservation;
    return [
      Text('Capacity: ${result.capacity}'),
      Text('Enrolled: ${result.enrolled}'),
      Text('Physically empty seats: ${result.physicallyEmpty}'),
      Text('Seats available to you: ${result.availableToYou}'),
      Text('Your registration: ${result.yourStatus}'),
      Semantics(liveRegion: true, child: Text('Expected outcome: ${result.outcome}')),
      if (reservation != null)
        Text('Reservation for ${reservation['programme']} until ${reservation['release_date']}.'),
      if (result.reason.isNotEmpty) Text(result.reason),
      if (result.nextAction.isNotEmpty) Text(result.nextAction),
    ];
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<_SeatPreview>(
        future: preview,
        builder: (context, snapshot) {
          final ready = snapshot.connectionState == ConnectionState.done;
          final result = ready ? snapshot.data : null;
          final error = ready ? snapshot.error : null;
          final canConfirm = result?.outcome == 'Enrolled' ||
              !swap && result?.outcome == 'Waitlisted';

          return AlertDialog(
            title: Text(widget.label),
            content: SizedBox(
              width: 400,
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(widget.title),
                    if (swap) ...[
                      DropdownButtonFormField<String>(
                        decoration: const InputDecoration(labelText: 'Section to drop'),
                        isExpanded: true,
                        items: [
                          for (final option in widget.sources!)
                            DropdownMenuItem(
                              value: option['id'] as String,
                              child: Text(option['label'] as String,
                                  overflow: TextOverflow.ellipsis),
                            ),
                        ],
                        onChanged: (value) => setState(() {
                          source = value;
                          preview = value == null ? null : load();
                        }),
                      ),
                      const SizedBox(height: 12),
                      const Text('A successful swap drops the selected section and enrols you here.'),
                      const Text('Your place in the selected section stays until a swap succeeds.'),
                    ],
                    const SizedBox(height: 12),
                    if (result != null) ...facts(result),
                    if (error != null)
                      Semantics(
                        liveRegion: true,
                        child: Text(error is ApiError ? error.message : 'Could not check current availability.'),
                      ),
                    if (snapshot.connectionState == ConnectionState.waiting)
                      const Center(child: CircularProgressIndicator()),
                  ],
                ),
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context),
                child: const Text('Cancel'),
              ),
              if (error != null)
                TextButton(
                  onPressed: () => setState(() => preview = load()),
                  child: const Text('Retry'),
                ),
              FilledButton(
                onPressed: canConfirm
                    ? () => Navigator.pop(context, <String, String>{
                          if (swap) 'source': source!,
                          if (!swap) 'expected_status': result!.outcome,
                        })
                    : null,
                child: Text(widget.label),
              ),
            ],
          );
        },
      );
}
