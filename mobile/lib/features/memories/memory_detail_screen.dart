import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import '../../models/memory_model.dart';
import '../../providers/app_providers.dart';

class MemoryDetailScreen extends ConsumerStatefulWidget {
  const MemoryDetailScreen({super.key, required this.memoryId});

  final String memoryId;

  @override
  ConsumerState<MemoryDetailScreen> createState() => _MemoryDetailScreenState();
}

class _MemoryDetailScreenState extends ConsumerState<MemoryDetailScreen> {
  bool _busy = false;
  String? _resolvedPlace;
  bool _placeRequested = false;
  bool _placeDone = false;

  /// The list endpoint only returns place names that are already known. This asks the server
  /// for this one memory, which may look the name up (for example online) the first time.
  Future<void> _resolvePlace() async {
    try {
      final fresh = await ref.read(apiServiceProvider).fetchMemory(widget.memoryId);
      if (mounted) setState(() => _resolvedPlace = fresh.locationName);
    } catch (_) {
      // Keep showing the fallback text.
    } finally {
      if (mounted) setState(() => _placeDone = true);
    }
  }

  Future<void> _deleteMemory(MemoryModel memory) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete memory?'),
        content: Text('Permanently delete "${memory.fileName}" and its stored media?'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;

    setState(() => _busy = true);
    try {
      await ref.read(memoriesProvider.notifier).deleteMemory(memory.id);
      if (mounted) {
        context.pop();
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Memory deleted.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Failed to delete memory: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _reprocess(MemoryModel memory) async {
    setState(() => _busy = true);
    try {
      await ref.read(memoriesProvider.notifier).reprocessMemory(memory.id);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Memory reprocessed successfully.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Reprocessing failed: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final memories = ref.watch(memoriesProvider).valueOrNull ?? const <MemoryModel>[];
    final memory = memories.where((m) => m.id == widget.memoryId).firstOrNull;
    final client = ref.watch(apiClientProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    if (memory == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Memory')),
        body: const Center(child: Text('Memory not found or still loading.')),
      );
    }

    final entities = (memory.metadata['entities'] as Map<String, dynamic>?) ?? const {};
    final hasGps = memory.latitude != null && memory.longitude != null;
    final placeName = memory.locationName ?? _resolvedPlace;
    if (hasGps && placeName == null && !_placeRequested) {
      _placeRequested = true;
      WidgetsBinding.instance.addPostFrameCallback((_) => _resolvePlace());
    }

    return Scaffold(
      appBar: AppBar(
        title: Text(memory.fileName, overflow: TextOverflow.ellipsis),
        actions: [
          IconButton(
            tooltip: 'Reprocess AI',
            onPressed: _busy ? null : () => _reprocess(memory),
            icon: const Icon(Icons.refresh),
          ),
          IconButton(
            tooltip: 'Delete Memory',
            onPressed: _busy ? null : () => _deleteMemory(memory),
            icon: const Icon(Icons.delete_outline),
          ),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (memory.isVisual)
            ClipRRect(
              borderRadius: BorderRadius.circular(16),
              child: Image.network(
                client.resolveMediaUrl(memory.fileUrl),
                headers: client.authHeaders,
                height: 240,
                width: double.infinity,
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => Container(
                  height: 160,
                  color: scheme.surfaceContainerHighest,
                  child: const Center(child: Icon(Icons.broken_image_outlined, size: 42)),
                ),
              ),
            ),
          const SizedBox(height: 16),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _DetailRow('Type', memory.sourceType.toUpperCase()),
                  _DetailRow(
                    'Captured',
                    memory.metadata['timestamp_source'] == 'upload_time'
                        ? 'Unknown (only the import time, ${DateFormat('MMM d, y').format(memory.effectiveDate)}, is known)'
                        : DateFormat('MMM d, y • h:mm a').format(memory.effectiveDate),
                  ),
                  _DetailRow('Status', memory.processingStatus),
                  if (hasGps)
                    _DetailRow(
                      'Location',
                      placeName ??
                          (_placeDone
                              ? 'Place name unavailable (${memory.latitude!.toStringAsFixed(4)}, ${memory.longitude!.toStringAsFixed(4)})'
                              : 'Looking up place name...'),
                    ),
                  _DetailRow(
                    'Embeddings',
                    'Text (384d): ${memory.hasTextEmbedding ? 'Yes' : 'No'} • Image (512d): ${memory.hasImageEmbedding ? 'Yes' : 'No'}',
                  ),
                ],
              ),
            ),
          ),
          if (memory.processingError != null) ...[
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Text(
                  'Processing error: ${memory.processingError}',
                  style: TextStyle(color: scheme.error),
                ),
              ),
            ),
          ],
          if ((memory.content ?? '').isNotEmpty || (memory.extractedText ?? '').isNotEmpty) ...[
            const SizedBox(height: 16),
            Text('Extracted Content & OCR',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: SelectableText(
                  memory.content ?? memory.extractedText ?? '',
                  style: theme.textTheme.bodyMedium?.copyWith(height: 1.45),
                ),
              ),
            ),
          ],
          if ((memory.imageDescription ?? '').isNotEmpty) ...[
            const SizedBox(height: 16),
            Text('Visual Metadata Summary',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(memory.imageDescription!),
              ),
            ),
          ],
          if (entities.isNotEmpty) ...[
            const SizedBox(height: 16),
            Text('Extracted Signals',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: entities.entries
                      .where((e) => (e.value as List<dynamic>?)?.isNotEmpty == true)
                      .map(
                        (e) => Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                e.key.replaceAll('_', ' ').toUpperCase(),
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: scheme.primary,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                              const SizedBox(height: 4),
                              Wrap(
                                spacing: 6,
                                runSpacing: 6,
                                children: (e.value as List<dynamic>)
                                    .map((val) => Chip(
                                          label: Text(val.toString(), style: const TextStyle(fontSize: 12)),
                                          visualDensity: VisualDensity.compact,
                                        ))
                                    .toList(),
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
          if (memory.events.isNotEmpty) ...[
            const SizedBox(height: 16),
            Text('Associated Events',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            ...memory.events.map(
              (ev) => Card(
                child: ListTile(
                  leading: const Icon(Icons.auto_awesome_mosaic_outlined),
                  title: Text(ev.title),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/events/${ev.eventId}'),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _DetailRow extends StatelessWidget {
  const _DetailRow(this.label, this.value);

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 96,
            child: Text(
              label,
              style: Theme.of(context).textTheme.labelMedium?.copyWith(
                    color: Theme.of(context).colorScheme.onSurfaceVariant,
                  ),
            ),
          ),
          Expanded(
            child: Text(
              value,
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w500),
            ),
          ),
        ],
      ),
    );
  }
}
