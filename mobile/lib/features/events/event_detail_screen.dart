import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import '../../models/event_model.dart';
import '../../providers/app_providers.dart';
import '../../widgets/memory_card.dart';

class EventDetailScreen extends ConsumerStatefulWidget {
  const EventDetailScreen({super.key, required this.eventId});

  final String eventId;

  @override
  ConsumerState<EventDetailScreen> createState() => _EventDetailScreenState();
}

class _EventDetailScreenState extends ConsumerState<EventDetailScreen> {
  final Set<String> _selectedForSplit = {};
  bool _busy = false;

  Future<void> _editEventDialog(EventModel event) async {
    final titleCtrl = TextEditingController(text: event.title);
    final locCtrl = TextEditingController(text: event.location ?? '');
    final summaryCtrl = TextEditingController(text: event.summary);

    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Edit Event Details'),
        content: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: titleCtrl,
                decoration: const InputDecoration(labelText: 'Title'),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: locCtrl,
                decoration: const InputDecoration(labelText: 'Location'),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: summaryCtrl,
                maxLines: 3,
                decoration: const InputDecoration(labelText: 'Summary'),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Save')),
        ],
      ),
    );

    if (saved != true) return;

    setState(() => _busy = true);
    try {
      await ref.read(apiServiceProvider).updateEvent(
            event.id,
            title: titleCtrl.text.trim(),
            location: locCtrl.text.trim(),
            summary: summaryCtrl.text.trim(),
          );
      await ref.read(eventsProvider.notifier).refresh();
      await ref.read(memoriesProvider.notifier).refresh();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Update failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _mergeWithAnotherEvent(EventModel current, List<EventModel> allEvents) async {
    final others = allEvents.where((e) => e.id != current.id).toList();
    if (others.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No other events available to merge.')),
      );
      return;
    }

    final selectedId = await showDialog<String>(
      context: context,
      builder: (ctx) => SimpleDialog(
        title: const Text('Merge another event into this one'),
        children: others
            .map(
              (other) => SimpleDialogOption(
                onPressed: () => Navigator.pop(ctx, other.id),
                child: Text('${other.title} (${other.memoryCount} items)'),
              ),
            )
            .toList(),
      ),
    );
    if (selectedId == null) return;

    setState(() => _busy = true);
    try {
      await ref.read(apiServiceProvider).mergeEvents(
            current.id,
            sourceEventIds: [selectedId],
          );
      await ref.read(eventsProvider.notifier).refresh();
      await ref.read(memoriesProvider.notifier).refresh();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Merge failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _splitSelected(EventModel event) async {
    if (_selectedForSplit.isEmpty || _selectedForSplit.length >= event.memories.length) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Select at least 1 memory (and leave at least 1 in this event) to split.'),
        ),
      );
      return;
    }

    final titleCtrl = TextEditingController(text: '${event.title} (Split)');
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Split Selected Memories'),
        content: TextField(
          controller: titleCtrl,
          decoration: const InputDecoration(labelText: 'New event title'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Split')),
        ],
      ),
    );
    if (confirmed != true) return;

    setState(() => _busy = true);
    try {
      await ref.read(apiServiceProvider).splitEvent(
            event.id,
            memoryIds: _selectedForSplit.toList(),
            newTitle: titleCtrl.text.trim(),
          );
      _selectedForSplit.clear();
      await ref.read(eventsProvider.notifier).refresh();
      await ref.read(memoriesProvider.notifier).refresh();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Split failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _removeMemoryFromEvent(EventModel event, String memoryId) async {
    if (event.memories.length <= 1) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('An event must keep at least one memory.')),
      );
      return;
    }
    final remaining = event.memories
        .map((m) => m.memory.id)
        .where((id) => id != memoryId)
        .toList();

    setState(() => _busy = true);
    try {
      await ref.read(apiServiceProvider).updateEvent(event.id, memoryIds: remaining);
      await ref.read(eventsProvider.notifier).refresh();
      await ref.read(memoriesProvider.notifier).refresh();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Remove failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final allEvents = ref.watch(eventsProvider).valueOrNull ?? const <EventModel>[];
    final event = allEvents.where((e) => e.id == widget.eventId).firstOrNull;
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    if (event == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Event Details')),
        body: const Center(child: Text('Event not found.')),
      );
    }

    final photos = event.memories.where((m) => m.memory.isVisual).toList();
    final docsNotes = event.memories.where((m) => !m.memory.isVisual).toList();

    return Scaffold(
      appBar: AppBar(
        title: Text(event.title, overflow: TextOverflow.ellipsis),
        actions: [
          IconButton(
            tooltip: 'Edit Event',
            onPressed: _busy ? null : () => _editEventDialog(event),
            icon: const Icon(Icons.edit_outlined),
          ),
          PopupMenuButton<String>(
            onSelected: (value) {
              if (value == 'merge') _mergeWithAnotherEvent(event, allEvents);
              if (value == 'split') _splitSelected(event);
            },
            itemBuilder: (_) => const [
              PopupMenuItem(value: 'merge', child: Text('Merge with another event')),
              PopupMenuItem(value: 'split', child: Text('Split selected memories')),
            ],
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 28),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Chip(
                        label: Text(
                          '${event.confidenceLabel.toUpperCase()} (${(event.confidence * 100).round()}%)',
                          style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                        ),
                        visualDensity: VisualDensity.compact,
                      ),
                      const SizedBox(width: 8),
                      if (event.isUserEdited)
                        const Chip(
                          label: Text('USER EDITED', style: TextStyle(fontSize: 11)),
                          visualDensity: VisualDensity.compact,
                        ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  if (event.startTime != null)
                    Text(
                      '${DateFormat('MMM d, y • h:mm a').format(event.startTime!)}'
                      '${event.endTime != null ? ' — ${DateFormat('h:mm a').format(event.endTime!)}' : ''}',
                      style: theme.textTheme.labelLarge?.copyWith(color: scheme.primary),
                    ),
                  if (event.location != null && event.location!.isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Row(
                      children: [
                        Icon(Icons.place_outlined, size: 15, color: scheme.onSurfaceVariant),
                        const SizedBox(width: 4),
                        Text(event.location!, style: theme.textTheme.bodySmall),
                      ],
                    ),
                  ],
                  const SizedBox(height: 10),
                  Text(event.summary, style: theme.textTheme.bodyMedium?.copyWith(height: 1.4)),
                  const SizedBox(height: 8),
                  Text(
                    event.confidenceNote,
                    style: theme.textTheme.labelSmall?.copyWith(color: scheme.onSurfaceVariant),
                  ),
                ],
              ),
            ),
          ),
          if (event.evidence.isNotEmpty) ...[
            const SizedBox(height: 18),
            Text('Reconstruction Evidence',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(
                  children: event.evidence
                      .map(
                        (ev) => Padding(
                          padding: const EdgeInsets.symmetric(vertical: 5),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Icon(Icons.check_circle_outline, size: 17, color: scheme.primary),
                              const SizedBox(width: 10),
                              Expanded(
                                child: Text(
                                  ev.detail,
                                  style: theme.textTheme.bodySmall?.copyWith(height: 1.35),
                                ),
                              ),
                            ],
                          ),
                        ),
                      )
                      .toList(),
                ),
              ),
            ),
          ],
          if (photos.isNotEmpty) ...[
            const SizedBox(height: 18),
            Text('Photos & Screenshots (${photos.length})',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            SizedBox(
              height: 112,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: photos.length,
                separatorBuilder: (_, _) => const SizedBox(width: 10),
                itemBuilder: (context, idx) {
                  final mem = photos[idx].memory;
                  return InkWell(
                    onTap: () => context.push('/memories/${mem.id}'),
                    child: Column(
                      children: [
                        MemoryThumbnail(memory: mem, size: 84, borderRadius: 14),
                        const SizedBox(height: 4),
                        SizedBox(
                          width: 84,
                          child: Text(
                            mem.fileName,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            textAlign: TextAlign.center,
                            style: theme.textTheme.labelSmall,
                          ),
                        ),
                      ],
                    ),
                  );
                },
              ),
            ),
          ],
          if (docsNotes.isNotEmpty) ...[
            const SizedBox(height: 18),
            Text('Documents & Notes (${docsNotes.length})',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            ...docsNotes.map(
              (link) => Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: MemoryListTileCard(
                  memory: link.memory,
                  onTap: () => context.push('/memories/${link.memory.id}'),
                ),
              ),
            ),
          ],
          const SizedBox(height: 18),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('Event Timeline & Corrections',
                  style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
              if (_selectedForSplit.isNotEmpty)
                FilledButton.tonal(
                  onPressed: _busy ? null : () => _splitSelected(event),
                  child: Text('Split (${_selectedForSplit.length})'),
                ),
            ],
          ),
          const SizedBox(height: 8),
          ...event.memories.map((link) {
            final m = link.memory;
            final checked = _selectedForSplit.contains(m.id);
            return Card(
              margin: const EdgeInsets.only(bottom: 8),
              child: ListTile(
                leading: Checkbox(
                  value: checked,
                  onChanged: (val) {
                    setState(() {
                      if (val == true) {
                        _selectedForSplit.add(m.id);
                      } else {
                        _selectedForSplit.remove(m.id);
                      }
                    });
                  },
                ),
                title: Text(m.fileName, maxLines: 1, overflow: TextOverflow.ellipsis),
                subtitle: Text(
                  '${DateFormat('MMM d, h:mm a').format(m.effectiveDate)} • ${m.sourceType}',
                ),
                trailing: IconButton(
                  tooltip: 'Remove from event',
                  onPressed: _busy ? null : () => _removeMemoryFromEvent(event, m.id),
                  icon: const Icon(Icons.link_off_outlined),
                ),
                onTap: () => context.push('/memories/${m.id}'),
              ),
            );
          }),
        ],
      ),
    );
  }
}
