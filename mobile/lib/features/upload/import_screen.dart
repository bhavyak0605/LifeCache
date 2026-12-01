import 'dart:typed_data';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';

import '../../models/memory_model.dart';
import '../../providers/app_providers.dart';

class ImportScreen extends ConsumerStatefulWidget {
  const ImportScreen({super.key});

  @override
  ConsumerState<ImportScreen> createState() => _ImportScreenState();
}

class _ImportScreenState extends ConsumerState<ImportScreen> {
  final ImagePicker _imagePicker = ImagePicker();
  final TextEditingController _noteTitleCtrl = TextEditingController();
  final TextEditingController _noteContentCtrl = TextEditingController();

  bool _uploading = false;
  double _uploadProgress = 0.0;
  List<MemoryUploadResultItem> _results = const [];
  String? _errorMessage;

  @override
  void dispose() {
    _noteTitleCtrl.dispose();
    _noteContentCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickImages() async {
    final images = await _imagePicker.pickMultiImage();
    if (images.isEmpty) return;
    final payload = <({String name, Uint8List bytes})>[];
    for (final img in images) {
      payload.add((name: img.name, bytes: await img.readAsBytes()));
    }
    await _uploadPayloads(payload);
  }

  Future<void> _pickAnySupportedFiles() async {
    final res = await FilePicker.platform.pickFiles(
      allowMultiple: true,
      withData: true,
      type: FileType.custom,
      allowedExtensions: ['jpg', 'jpeg', 'png', 'webp', 'pdf', 'txt', 'wav', 'mp3', 'm4a'],
    );
    if (res == null || res.files.isEmpty) return;
    final payload = <({String name, Uint8List bytes})>[];
    for (final f in res.files) {
      final bytes = f.bytes;
      if (bytes != null) {
        payload.add((name: f.name, bytes: bytes));
      }
    }
    if (payload.isEmpty) return;
    await _uploadPayloads(payload);
  }

  Future<void> _uploadPayloads(List<({String name, Uint8List bytes})> files) async {
    setState(() {
      _uploading = true;
      _uploadProgress = 0.0;
      _errorMessage = null;
      _results = const [];
    });

    try {
      final results = await ref.read(apiServiceProvider).uploadFiles(
            files,
            onProgress: (sent, total) {
              if (total > 0 && mounted) {
                setState(() => _uploadProgress = sent / total);
              }
            },
          );
      setState(() => _results = results);
      await ref.read(memoriesProvider.notifier).refresh();
    } catch (e) {
      setState(() => _errorMessage = 'Upload failed: $e');
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _saveNote() async {
    final content = _noteContentCtrl.text.trim();
    if (content.isEmpty) return;
    final title = _noteTitleCtrl.text.trim().isEmpty
        ? 'Personal Note'
        : _noteTitleCtrl.text.trim();

    setState(() {
      _uploading = true;
      _errorMessage = null;
    });
    try {
      final created = await ref.read(apiServiceProvider).createNote(
            title: title,
            content: content,
          );
      _noteTitleCtrl.clear();
      _noteContentCtrl.clear();
      setState(() {
        _results = [
          MemoryUploadResultItem(
            fileName: created.fileName,
            status: created.processingStatus,
            memory: created,
          ),
        ];
      });
      await ref.read(memoriesProvider.notifier).refresh();
    } catch (e) {
      setState(() => _errorMessage = 'Could not save note: $e');
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Import Memories')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('Import Photos & Media',
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  Text(
                    'Supported: JPG, JPEG, PNG, WEBP, PDF, TXT, WAV, MP3, M4A.',
                    style: theme.textTheme.bodySmall?.copyWith(color: scheme.onSurfaceVariant),
                  ),
                  const SizedBox(height: 14),
                  Row(
                    children: [
                      Expanded(
                        child: FilledButton.icon(
                          onPressed: _uploading ? null : _pickImages,
                          icon: const Icon(Icons.photo_library_outlined),
                          label: const Text('Photos'),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: _uploading ? null : _pickAnySupportedFiles,
                          icon: const Icon(Icons.folder_open_outlined),
                          label: const Text('Docs / Audio'),
                        ),
                      ),
                    ],
                  ),
                  if (_uploading) ...[
                    const SizedBox(height: 16),
                    LinearProgressIndicator(value: _uploadProgress > 0 && _uploadProgress < 1 ? _uploadProgress : null),
                    const SizedBox(height: 6),
                    Text(
                      _uploadProgress >= 1
                          ? 'Running OCR, metadata extraction, and AI embeddings...'
                          : 'Uploading selected memories...',
                      style: theme.textTheme.labelSmall,
                    ),
                  ],
                ],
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
                  Text('Write a Personal Note',
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _noteTitleCtrl,
                    decoration: const InputDecoration(labelText: 'Note title (optional)'),
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    controller: _noteContentCtrl,
                    maxLines: 4,
                    decoration: const InputDecoration(
                      labelText: 'What happened, who you met, or where you went...',
                    ),
                  ),
                  const SizedBox(height: 12),
                  Align(
                    alignment: Alignment.centerRight,
                    child: FilledButton.tonalIcon(
                      onPressed: _uploading ? null : _saveNote,
                      icon: const Icon(Icons.note_add_outlined),
                      label: const Text('Save Note Memory'),
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (_errorMessage != null) ...[
            const SizedBox(height: 14),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Text(_errorMessage!, style: TextStyle(color: scheme.error)),
              ),
            ),
          ],
          if (_results.isNotEmpty) ...[
            const SizedBox(height: 18),
            Text('Import Results',
                style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            ..._results.map(
              (r) => Card(
                margin: const EdgeInsets.only(bottom: 8),
                child: ListTile(
                  leading: Icon(
                    r.status == 'completed' ? Icons.check_circle_outline : Icons.error_outline,
                    color: r.status == 'completed' ? const Color(0xFF1B7F5C) : scheme.error,
                  ),
                  title: Text(r.fileName),
                  subtitle: Text(
                    r.error ??
                        'Processed (${r.memory?.sourceType ?? 'memory'}) • ${r.status}',
                  ),
                ),
              ),
            ),
            const SizedBox(height: 8),
            FilledButton.icon(
              onPressed: _uploading
                  ? null
                  : () async {
                      await ref.read(eventsProvider.notifier).reconstruct();
                      if (context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(
                          const SnackBar(content: Text('Events updated with newly imported memories.')),
                        );
                      }
                    },
              icon: const Icon(Icons.auto_fix_high_outlined),
              label: const Text('Reconstruct Events Now'),
            ),
          ],
        ],
      ),
    );
  }
}
