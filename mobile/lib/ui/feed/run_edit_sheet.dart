import 'package:flutter/material.dart';

import '../../core/theme.dart';
import '../../data/models/social_models.dart';

/// What the owner chose in [showRunEditSheet].
class RunEdit {
  const RunEdit({required this.title, required this.description, required this.visibility, required this.routeShared});
  final String title;
  final String description;
  final String visibility;
  final bool routeShared;
}

/// The owner names a run and chooses who sees it (design v2: title, description, visibility, route sharing).
/// [onSave] sends it and returns a sentence for the user on failure; the sheet closes on success.
Future<void> showRunEditSheet(
  BuildContext context, {
  required RunCard card,
  required Future<String?> Function(RunEdit edit) onSave,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    backgroundColor: context.lr.surface,
    shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(26))),
    builder: (_) => _RunEditSheet(card: card, onSave: onSave),
  );
}

class _RunEditSheet extends StatefulWidget {
  const _RunEditSheet({required this.card, required this.onSave});
  final RunCard card;
  final Future<String?> Function(RunEdit edit) onSave;

  @override
  State<_RunEditSheet> createState() => _RunEditSheetState();
}

class _RunEditSheetState extends State<_RunEditSheet> {
  late final TextEditingController _title = TextEditingController(text: widget.card.title ?? '');
  late final TextEditingController _desc = TextEditingController(text: widget.card.description ?? '');
  late String _visibility = widget.card.visibility;
  late bool _route = widget.card.routeShared;
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _title.dispose();
    _desc.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    setState(() {
      _saving = true;
      _error = null;
    });
    final error = await widget.onSave(RunEdit(
      title: _title.text,
      description: _desc.text,
      visibility: _visibility,
      routeShared: _route,
    ));
    if (!mounted) return;
    if (error == null) {
      Navigator.of(context).pop();
    } else {
      setState(() {
        _saving = false;
        _error = error;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = context.lr;
    InputDecoration deco(String hint) => InputDecoration(
          hintText: hint,
          hintStyle: LrText.body(15, color: c.muted),
          filled: true,
          fillColor: c.raised,
          counterStyle: LrText.body(12, color: c.muted),
          contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide(color: c.line)),
          enabledBorder:
              OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide(color: c.line)),
          focusedBorder:
              OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide(color: c.accent)),
        );

    Widget option(String value, String label, String text, IconData icon) {
      final on = _visibility == value;
      return Semantics(
        button: true,
        selected: on,
        label: '$label. $text',
        excludeSemantics: true,
        child: InkWell(
          key: Key('run_visibility_$value'),
          onTap: _saving ? null : () => setState(() => _visibility = value),
          borderRadius: BorderRadius.circular(14),
          child: Container(
            constraints: const BoxConstraints(minHeight: 56),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              color: on ? c.accent.withValues(alpha: 0.12) : c.raised,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: on ? c.accent : c.line),
            ),
            child: Row(
              children: [
                Icon(icon, size: 20, color: on ? c.accentText : c.muted),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(label, style: LrText.body(15, weight: FontWeight.w600, color: c.text)),
                      Text(text, style: LrText.body(13, color: c.text2, height: 1.3)),
                    ],
                  ),
                ),
                if (on) Icon(Icons.check, size: 20, color: c.accentText),
              ],
            ),
          ),
        ),
      );
    }

    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
      child: SingleChildScrollView(
        key: const Key('run_edit_sheet'),
        padding: const EdgeInsets.fromLTRB(20, 12, 20, 20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 4,
                decoration: BoxDecoration(color: c.line, borderRadius: BorderRadius.circular(2)),
              ),
            ),
            const SizedBox(height: 16),
            Text('EDIT RUN', style: LrText.display(28, color: c.text, height: 1)),
            const SizedBox(height: 16),
            TextField(
              key: const Key('run_title_field'),
              controller: _title,
              maxLength: 60,
              enabled: !_saving,
              textCapitalization: TextCapitalization.sentences,
              style: LrText.body(16, color: c.text),
              decoration: deco('Title, like "Canal loop"'),
            ),
            const SizedBox(height: 6),
            TextField(
              key: const Key('run_description_field'),
              controller: _desc,
              maxLength: 200,
              minLines: 2,
              maxLines: 4,
              enabled: !_saving,
              textCapitalization: TextCapitalization.sentences,
              style: LrText.body(15, color: c.text),
              decoration: deco('How did it go?'),
            ),
            const SizedBox(height: 10),
            if (widget.card.isFromStrava)
              Row(
                key: const Key('run_edit_strava_private'),
                children: [
                  Icon(Icons.lock_outline, size: 18, color: c.muted),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text('From Strava. Strava only lets LoopRun show this run and its route to you.',
                        style: LrText.body(13, color: c.text2, height: 1.3)),
                  ),
                ],
              )
            else ...[
            Text('WHO SEES IT', style: LrText.label(13, color: c.muted)),
            const SizedBox(height: 8),
            option(RunVisibility.followers, 'Followers', 'In the feed of people who follow you.', Icons.group_outlined),
            const SizedBox(height: 8),
            option(
                RunVisibility.public, 'Everyone', 'Also on Discover for runners who do not follow you.', Icons.public),
            const SizedBox(height: 8),
            option(RunVisibility.private, 'Only you', 'Nobody else sees this run.', Icons.lock_outline),
            const SizedBox(height: 12),
            SwitchListTile(
              key: const Key('run_route_switch'),
              value: _route && _visibility != RunVisibility.private,
              onChanged: _saving || _visibility == RunVisibility.private ? null : (v) => setState(() => _route = v),
              contentPadding: EdgeInsets.zero,
              activeThumbColor: c.accent,
              title: Text('Share the route', style: LrText.body(15, weight: FontWeight.w600, color: c.text)),
              subtitle: Text(
                'A simplified line. The first and last 200 m and anything inside your home zones are left out.',
                style: LrText.body(13, color: c.text2, height: 1.3),
              ),
            ),
            ],
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(_error!, key: const Key('run_edit_error'), style: LrText.body(14, color: c.danger)),
              ),
            const SizedBox(height: 14),
            SizedBox(
              height: 52,
              child: FilledButton(
                key: const Key('run_edit_save'),
                onPressed: _saving ? null : _save,
                style: FilledButton.styleFrom(
                  backgroundColor: c.accent,
                  foregroundColor: c.onAccent,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                ),
                child: _saving
                    ? SizedBox(
                        width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 3, color: c.onAccent))
                    : Text('SAVE', style: LrText.label(17, color: c.onAccent, tracking: 0.12)),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
