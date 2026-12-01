import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../models/memory_model.dart';
import '../../providers/app_providers.dart';
import '../../widgets/memory_card.dart';

class TimelineScreen extends ConsumerStatefulWidget {
  const TimelineScreen({super.key});

  @override
  ConsumerState<TimelineScreen> createState() => _TimelineScreenState();
}

class _TimelineScreenState extends ConsumerState<TimelineScreen> {
  String _selectedFilter = 'all';

  static const _filters = [
    ('all', 'All'),
    ('photo', 'Photos'),
    ('screenshot', 'Screenshots'),
    ('document', 'Docs'),
    ('note', 'Notes'),
    ('audio', 'Audio'),
  ];

  Map<String, List<MemoryModel>> _groupMemories(List<MemoryModel> items) {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final yesterday = today.subtract(const Duration(days: 1));
    final weekStart = today.subtract(const Duration(days: 7));

    final groups = <String, List<MemoryModel>>{
      'Today': [],
      'Yesterday': [],
      'This Week': [],
      'Previous Months': [],
    };

    for (final m in items) {
      final d = m.effectiveDate;
      final day = DateTime(d.year, d.month, d.day);
      if (day == today) {
        groups['Today']!.add(m);
      } else if (day == yesterday) {
        groups['Yesterday']!.add(m);
      } else if (day.isAfter(weekStart)) {
        groups['This Week']!.add(m);
      } else {
        groups['Previous Months']!.add(m);
      }
    }
    groups.removeWhere((_, list) => list.isEmpty);
    return groups;
  }

  @override
  Widget build(BuildContext context) {
    final memoriesAsync = ref.watch(memoriesProvider);
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Memory Timeline'),
        actions: [
          IconButton(
            tooltip: 'Import Memories',
            onPressed: () => context.push('/import'),
            icon: const Icon(Icons.add_circle_outline),
          ),
        ],
      ),
      body: Column(
        children: [
          SizedBox(
            height: 52,
            child: ListView.separated(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              scrollDirection: Axis.horizontal,
              itemCount: _filters.length,
              separatorBuilder: (_, _) => const SizedBox(width: 8),
              itemBuilder: (context, index) {
                final (key, label) = _filters[index];
                return ChoiceChip(
                  label: Text(label),
                  selected: _selectedFilter == key,
                  onSelected: (_) => setState(() => _selectedFilter = key),
                );
              },
            ),
          ),
          Expanded(
            child: memoriesAsync.when(
              data: (memories) {
                final filtered = _selectedFilter == 'all'
                    ? memories
                    : memories.where((m) => m.sourceType == _selectedFilter).toList();

                if (filtered.isEmpty) {
                  return Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.history_toggle_off_outlined,
                              size: 48, color: theme.colorScheme.outline),
                          const SizedBox(height: 12),
                          Text(
                            'No memories in this view yet.',
                            style: theme.textTheme.titleSmall,
                          ),
                          const SizedBox(height: 8),
                          FilledButton.tonalIcon(
                            onPressed: () => context.push('/import'),
                            icon: const Icon(Icons.upload_file_outlined),
                            label: const Text('Import Memories'),
                          ),
                        ],
                      ),
                    ),
                  );
                }

                final grouped = _groupMemories(filtered);
                return RefreshIndicator(
                  onRefresh: () => ref.read(memoriesProvider.notifier).refresh(),
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
                    children: [
                      for (final entry in grouped.entries) ...[
                        Padding(
                          padding: const EdgeInsets.only(top: 12, bottom: 8),
                          child: Text(
                            entry.key,
                            style: theme.textTheme.titleSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                              color: theme.colorScheme.primary,
                            ),
                          ),
                        ),
                        ...entry.value.map(
                          (m) => Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: MemoryListTileCard(
                              memory: m,
                              onTap: () => context.push('/memories/${m.id}'),
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                );
              },
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (err, _) => Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text('Failed to load timeline: $err', textAlign: TextAlign.center),
                      const SizedBox(height: 12),
                      FilledButton(
                        onPressed: () => ref.read(memoriesProvider.notifier).refresh(),
                        child: const Text('Retry'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
