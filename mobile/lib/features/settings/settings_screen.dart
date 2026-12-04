import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/constants/api_constants.dart';
import '../../providers/app_providers.dart';

class SettingsScreen extends ConsumerStatefulWidget {
  const SettingsScreen({super.key});

  @override
  ConsumerState<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends ConsumerState<SettingsScreen> {
  late final TextEditingController _urlCtrl;
  late final TextEditingController _userCtrl;
  String? _connectionStatus;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    final settings = ref.read(settingsProvider);
    _urlCtrl = TextEditingController(text: settings.baseUrl);
    _userCtrl = TextEditingController(text: settings.userId);
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _userCtrl.dispose();
    super.dispose();
  }

  Future<void> _saveAndTest() async {
    setState(() {
      _busy = true;
      _connectionStatus = null;
    });
    await ref.read(settingsProvider.notifier).setBaseUrl(_urlCtrl.text);
    await ref.read(settingsProvider.notifier).setUserId(_userCtrl.text);

    try {
      final health = await ref.read(apiServiceProvider).checkHealth();
      setState(() {
        _connectionStatus =
            'Connected (${health['service']} • ${health['database_mode']})';
      });
      ref.invalidate(healthStatusProvider);
      await ref.read(memoriesProvider.notifier).refresh();
      await ref.read(eventsProvider.notifier).refresh();
    } catch (e) {
      setState(() => _connectionStatus = 'Connection failed: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteAllMemories() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete all memories?'),
        content: const Text(
          'This will permanently delete all imported memories, events, embeddings, and stored media files for this profile.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete All'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;

    setState(() => _busy = true);
    try {
      final deleted = await ref.read(memoriesProvider.notifier).deleteAll();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Deleted $deleted memories and associated events.')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Delete all failed: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = ref.watch(settingsProvider);
    final memories = ref.watch(memoriesProvider).valueOrNull ?? const [];
    final totalBytes = memories.fold<int>(0, (sum, m) => sum + m.fileSizeBytes);
    final totalKb = (totalBytes / 1024).toStringAsFixed(1);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Profile & Backend Connection',
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _userCtrl,
                    decoration: const InputDecoration(labelText: 'Profile / User ID'),
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: _urlCtrl,
                    decoration: InputDecoration(
                      labelText: 'FastAPI Backend URL',
                      helperText:
                          'Android Emulator: http://10.0.2.2:8000/api • Local/Web/ADB: ${ApiConstants.localHostBaseUrl}',
                    ),
                  ),
                  const SizedBox(height: 12),
                  FilledButton.tonalIcon(
                    onPressed: _busy ? null : _saveAndTest,
                    icon: const Icon(Icons.wifi_tethering_outlined),
                    label: const Text('Save & Test Connection'),
                  ),
                  if (_connectionStatus != null) ...[
                    const SizedBox(height: 8),
                    Text(_connectionStatus!, style: theme.textTheme.bodySmall),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Appearance',
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 10),
                  SegmentedButton<ThemeMode>(
                    segments: const [
                      ButtonSegment(value: ThemeMode.system, label: Text('System')),
                      ButtonSegment(value: ThemeMode.light, label: Text('Light')),
                      ButtonSegment(value: ThemeMode.dark, label: Text('Dark')),
                    ],
                    selected: {settings.themeMode},
                    onSelectionChanged: (s) {
                      ref.read(settingsProvider.notifier).setThemeMode(s.first);
                    },
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Storage & Privacy',
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 8),
                  Text(
                    'Stored memories: ${memories.length} ($totalKb KB)\n'
                    'Private storage mode: explicit user import only, no background collection.',
                    style: theme.textTheme.bodySmall?.copyWith(color: scheme.onSurfaceVariant),
                  ),
                  const SizedBox(height: 12),
                  Wrap(
                    spacing: 10,
                    runSpacing: 10,
                    children: [
                      OutlinedButton.icon(
                        onPressed: _busy
                            ? null
                            : () async {
                                setState(() => _busy = true);
                                try {
                                  await ref.read(eventsProvider.notifier).seedDemo();
                                  if (context.mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      const SnackBar(content: Text('Demo dataset loaded.')),
                                    );
                                  }
                                } finally {
                                  if (mounted) setState(() => _busy = false);
                                }
                              },
                        icon: const Icon(Icons.science_outlined),
                        label: const Text('Load Sample Dataset'),
                      ),
                      OutlinedButton.icon(
                        onPressed: _busy ? null : _deleteAllMemories,
                        style: OutlinedButton.styleFrom(foregroundColor: scheme.error),
                        icon: const Icon(Icons.delete_forever_outlined),
                        label: const Text('Delete All Memories'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 14),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('About LifeCache',
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  Text(
                    'LifeCache v1.0.0 — AI-Powered Personal Memory & Event Reconstruction System.\n'
                    'Uses MiniLM-L6-v2, CLIP ViT-B-32, OCR, DBSCAN event clustering, and evidence-grounded RAG.',
                    style: theme.textTheme.bodySmall?.copyWith(color: scheme.onSurfaceVariant),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
