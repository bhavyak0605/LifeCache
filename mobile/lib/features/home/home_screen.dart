import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:permission_handler/permission_handler.dart';

import '../../providers/app_providers.dart';
import '../../providers/scan_provider.dart';
import '../../services/gallery_scanner.dart';
import '../../widgets/event_card.dart';
import '../../widgets/memory_card.dart';

class HomeScreen extends ConsumerStatefulWidget {
  const HomeScreen({super.key});

  @override
  ConsumerState<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends ConsumerState<HomeScreen> {
  bool _seeding = false;
  static bool _autoScanTried = false;

  @override
  void initState() {
    super.initState();
    // Once per app launch: if the user already allowed gallery access, pick up new photos.
    if (!_autoScanTried) {
      _autoScanTried = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        ref.read(scanProvider.notifier).autoStartIfEnabled();
      });
    }
  }

  Future<void> _loadDemoDataset() async {
    setState(() => _seeding = true);
    try {
      await ref.read(eventsProvider.notifier).seedDemo();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Loaded sample memories and reconstructed events.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not seed sample dataset: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _seeding = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final memoriesAsync = ref.watch(memoriesProvider);
    final eventsAsync = ref.watch(eventsProvider);
    final healthAsync = ref.watch(healthStatusProvider);

    final memCount =
        ref.watch(memoryCountProvider).valueOrNull ?? memoriesAsync.valueOrNull?.length ?? 0;
    final eventCount = eventsAsync.valueOrNull?.length ?? 0;

    return Scaffold(
      appBar: AppBar(
        title: const Text('LifeCache'),
        actions: [
          IconButton(
            tooltip: 'Settings',
            onPressed: () => context.push('/settings'),
            icon: const Icon(Icons.settings_outlined),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(healthStatusProvider);
          ref.invalidate(memoryCountProvider);
          await Future.wait([
            ref.read(memoriesProvider.notifier).refresh(),
            ref.read(eventsProvider.notifier).refresh(),
          ]);
        },
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(18),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          'Your Personal Memory Vault',
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        healthAsync.when(
                          data: (h) => _StatusPill(
                            label: 'Online',
                            color: const Color(0xFF1B7F5C),
                          ),
                          loading: () => const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          ),
                          error: (_, _) => _StatusPill(
                            label: 'Offline',
                            color: scheme.error,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'Capture moments, connect related evidence across files, and recall events with grounded answers.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                        height: 1.4,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Row(
                      children: [
                        Expanded(
                          child: _MetricTile(
                            label: 'Memories',
                            value: '$memCount',
                            icon: Icons.collections_outlined,
                            onTap: () => context.go('/timeline'),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: _MetricTile(
                            label: 'Events',
                            value: '$eventCount',
                            icon: Icons.auto_awesome_mosaic_outlined,
                            onTap: () => context.go('/events'),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 14),
            const _ScanCard(),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: () => context.push('/import'),
                    icon: const Icon(Icons.add_photo_alternate_outlined),
                    label: const Text('Import Memories'),
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () => context.go('/assistant'),
                    icon: const Icon(Icons.question_answer_outlined),
                    label: const Text('Ask Assistant'),
                    style: OutlinedButton.styleFrom(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                    ),
                  ),
                ),
              ],
            ),
            if (memCount == 0 && !memoriesAsync.isLoading) ...[
              const SizedBox(height: 18),
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Try LifeCache with Sample Data',
                        style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'Import the synthetic hackathon dataset (event photos, registration screenshot, schedule PDF, organizer note, and restaurant photo) through the real AI pipeline.',
                        style: theme.textTheme.bodySmall?.copyWith(color: scheme.onSurfaceVariant),
                      ),
                      const SizedBox(height: 12),
                      FilledButton.tonalIcon(
                        onPressed: _seeding ? null : _loadDemoDataset,
                        icon: _seeding
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Icon(Icons.science_outlined),
                        label: Text(_seeding ? 'Processing Sample Dataset...' : 'Load Sample Dataset'),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            const SizedBox(height: 22),
            _SectionHeader(
              title: 'Recent Events',
              actionLabel: 'See all',
              onAction: () => context.go('/events'),
            ),
            const SizedBox(height: 10),
            eventsAsync.when(
              data: (events) {
                if (events.isEmpty) {
                  return _EmptyCard(
                    message:
                        'No reconstructed events yet. Import memories and tap Reconstruct in the Events tab.',
                  );
                }
                return Column(
                  children: events
                      .take(3)
                      .map(
                        (ev) => Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: EventCard(
                            event: ev,
                            onTap: () => context.push('/events/${ev.id}'),
                          ),
                        ),
                      )
                      .toList(),
                );
              },
              loading: () => const Center(
                child: Padding(
                  padding: EdgeInsets.all(24),
                  child: CircularProgressIndicator(),
                ),
              ),
              error: (err, _) => _ErrorCard(
                error: 'Unable to load events. Check Settings -> Server URL.\n$err',
                onRetry: () => ref.read(eventsProvider.notifier).refresh(),
              ),
            ),
            const SizedBox(height: 18),
            _SectionHeader(
              title: 'Recently Imported',
              actionLabel: 'Timeline',
              onAction: () => context.go('/timeline'),
            ),
            const SizedBox(height: 10),
            memoriesAsync.when(
              data: (memories) {
                if (memories.isEmpty) {
                  return _EmptyCard(
                    message: 'No memories imported yet. Tap Import Memories above to begin.',
                  );
                }
                return Column(
                  children: memories
                      .take(4)
                      .map(
                        (m) => Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: MemoryListTileCard(
                            memory: m,
                            onTap: () => context.push('/memories/${m.id}'),
                          ),
                        ),
                      )
                      .toList(),
                );
              },
              loading: () => const SizedBox.shrink(),
              error: (err, _) => _ErrorCard(
                error: 'Unable to load memories: $err',
                onRetry: () => ref.read(memoriesProvider.notifier).refresh(),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _StatusPill extends StatelessWidget {
  const _StatusPill({required this.label, required this.color});

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 7,
            height: 7,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          Text(
            label,
            style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: color),
          ),
        ],
      ),
    );
  }
}

class _MetricTile extends StatelessWidget {
  const _MetricTile({
    required this.label,
    required this.value,
    required this.icon,
    required this.onTap,
  });

  final String label;
  final String value;
  final IconData icon;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: scheme.primaryContainer.withValues(alpha: 0.28),
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            Icon(icon, color: scheme.primary),
            const SizedBox(width: 10),
            Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  value,
                  style: Theme.of(context).textTheme.titleLarge?.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                ),
                Text(
                  label,
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionHeader extends StatelessWidget {
  const _SectionHeader({
    required this.title,
    required this.actionLabel,
    required this.onAction,
  });

  final String title;
  final String actionLabel;
  final VoidCallback onAction;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Text(
          title,
          style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700),
        ),
        TextButton(onPressed: onAction, child: Text(actionLabel)),
      ],
    );
  }
}

class _EmptyCard extends StatelessWidget {
  const _EmptyCard({required this.message});

  final String message;

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Text(
          message,
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
        ),
      ),
    );
  }
}

class _ErrorCard extends StatelessWidget {
  const _ErrorCard({required this.error, required this.onRetry});

  final String error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(error, style: TextStyle(color: scheme.error, fontSize: 13)),
            const SizedBox(height: 10),
            TextButton.icon(
              onPressed: onRetry,
              icon: const Icon(Icons.refresh),
              label: const Text('Retry'),
            ),
          ],
        ),
      ),
    );
  }
}


/// Shows gallery-scan status: start, live progress, result, or what to fix.
class _ScanCard extends ConsumerWidget {
  const _ScanCard();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final scan = ref.watch(scanProvider);
    final notifier = ref.read(scanProvider.notifier);

    String title;
    String body;
    Widget? action;
    Widget? progress;

    switch (scan.phase) {
      case ScanPhase.scanning:
        title = 'Reading your gallery...';
        body = scan.total == 0
            ? 'Looking for photos...'
            : 'Scanned ${scan.done} of ${scan.total} - ${scan.uploaded} added, ${scan.skipped} already in LifeCache'
                '${scan.failed > 0 ? ', ${scan.failed} failed' : ''}. Keep the app open until it finishes.';
        progress = LinearProgressIndicator(value: scan.fraction);
        action = TextButton(onPressed: notifier.cancel, child: const Text('Stop'));
        break;
      case ScanPhase.done:
      case ScanPhase.cancelled:
        title = scan.phase == ScanPhase.done ? 'Gallery scan finished' : 'Gallery scan stopped';
        body = 'Android access: ${scan.limitedAccess ? 'selected photos only' : 'full gallery'}. '
            'LifeCache can see ${scan.total} photo(s) on this phone.\n'
            '${scan.uploaded} new, ${scan.skipped} already in LifeCache'
            '${scan.failed > 0 ? ', ${scan.failed} failed' : ''}.'
            '${scan.failed > 0 && scan.message != null ? '\nReason: ${scan.message}' : ''}'
            '${scan.limitedAccess ? '\nAndroid only shared the photos you selected, not your whole gallery. Open settings and choose "Allow all" to include everything.\n(${scan.accessDetail})' : ''}';
        action = Wrap(
          spacing: 8,
          children: [
            TextButton(
              onPressed: () => scan.failed > 0 ? notifier.retryFailed() : notifier.enableAndStart(),
              child: Text(scan.failed > 0 ? 'Retry failed' : 'Scan again'),
            ),
            if (scan.limitedAccess)
              TextButton(onPressed: openAppSettings, child: const Text('Open settings')),
          ],
        );
        break;
      case ScanPhase.permissionDenied:
        title = 'Photo access needed';
        body = 'Allow photo access so LifeCache can build your timeline automatically.';
        action = Wrap(
          spacing: 8,
          children: [
            FilledButton.tonal(
              onPressed: () => notifier.enableAndStart(),
              child: const Text('Allow access'),
            ),
            TextButton(onPressed: openAppSettings, child: const Text('Open settings')),
          ],
        );
        break;
      case ScanPhase.offline:
        title = 'Cannot reach LifeCache server';
        body = 'Check that the backend is running and the Backend URL in Settings is correct.';
        action = TextButton(
          onPressed: () => notifier.enableAndStart(),
          child: const Text('Retry'),
        );
        break;
      case ScanPhase.error:
        title = 'Scan stopped unexpectedly';
        body = scan.message ?? 'Unknown error.';
        action = TextButton(
          onPressed: () => notifier.enableAndStart(),
          child: const Text('Try again'),
        );
        break;
      case ScanPhase.idle:
        title = 'Build your timeline automatically';
        body = 'LifeCache reads the photos you allow (with their time and location) and groups them into events. No manual upload needed.';
        action = FilledButton.tonalIcon(
          onPressed: () => notifier.enableAndStart(),
          icon: const Icon(Icons.photo_library_outlined),
          label: const Text('Scan my gallery'),
        );
        break;
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 6),
            Text(
              body,
              style: theme.textTheme.bodySmall?.copyWith(
                color: scheme.onSurfaceVariant,
                height: 1.4,
              ),
            ),
            if (progress != null) ...[
              const SizedBox(height: 12),
              progress,
            ],
            if (action != null) ...[
              const SizedBox(height: 10),
              action,
            ],
            if (scan.phase != ScanPhase.scanning)
              TextButton.icon(
                onPressed: () => _showLibraryReport(context),
                icon: const Icon(Icons.info_outline, size: 18),
                label: const Text('What can LifeCache see?'),
              ),
          ],
        ),
      ),
    );
  }
}


Future<void> _showLibraryReport(BuildContext context) async {
  final report = await GalleryScanner.inspectLibrary();
  if (!context.mounted) return;
  await showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: const Text('What LifeCache can see'),
      content: SingleChildScrollView(child: Text(report)),
      actions: [TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Close'))],
    ),
  );
}
