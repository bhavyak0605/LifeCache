import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import '../models/memory_model.dart';
import '../providers/app_providers.dart';

/// Displays a clean thumbnail or source-type badge for any MemoryModel.
class MemoryThumbnail extends ConsumerWidget {
  const MemoryThumbnail({
    super.key,
    required this.memory,
    this.size = 64,
    this.borderRadius = 12,
  });

  final MemoryModel memory;
  final double size;
  final double borderRadius;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final client = ref.watch(apiClientProvider);
    final scheme = Theme.of(context).colorScheme;

    if (memory.isVisual) {
      return ClipRRect(
        borderRadius: BorderRadius.circular(borderRadius),
        child: Image.network(
          client.resolveMediaUrl(memory.fileUrl),
          headers: client.authHeaders,
          width: size,
          height: size,
          fit: BoxFit.cover,
          errorBuilder: (_, _, _) => _FallbackIconBox(
            sourceType: memory.sourceType,
            size: size,
            borderRadius: borderRadius,
            scheme: scheme,
          ),
        ),
      );
    }

    return _FallbackIconBox(
      sourceType: memory.sourceType,
      size: size,
      borderRadius: borderRadius,
      scheme: scheme,
    );
  }
}

class _FallbackIconBox extends StatelessWidget {
  const _FallbackIconBox({
    required this.sourceType,
    required this.size,
    required this.borderRadius,
    required this.scheme,
  });

  final String sourceType;
  final double size;
  final double borderRadius;
  final ColorScheme scheme;

  IconData _iconForType() {
    switch (sourceType) {
      case 'photo':
        return Icons.photo_outlined;
      case 'screenshot':
        return Icons.screenshot_outlined;
      case 'document':
        return Icons.picture_as_pdf_outlined;
      case 'audio':
        return Icons.graphic_eq_outlined;
      default:
        return Icons.notes_outlined;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: scheme.primaryContainer.withValues(alpha: 0.45),
        borderRadius: BorderRadius.circular(borderRadius),
      ),
      child: Icon(_iconForType(), color: scheme.primary, size: size * 0.42),
    );
  }
}

class MemoryListTileCard extends StatelessWidget {
  const MemoryListTileCard({
    super.key,
    required this.memory,
    required this.onTap,
  });

  final MemoryModel memory;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final dateStr = DateFormat('MMM d, y • h:mm a').format(memory.effectiveDate);

    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              MemoryThumbnail(memory: memory, size: 64),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        _SourceTypeChip(sourceType: memory.sourceType),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            dateStr,
                            style: theme.textTheme.labelSmall?.copyWith(
                              color: scheme.onSurfaceVariant,
                            ),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      memory.fileName,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      memory.displaySnippet,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                        height: 1.35,
                      ),
                    ),
                    if (memory.events.isNotEmpty) ...[
                      const SizedBox(height: 8),
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                        decoration: BoxDecoration(
                          color: scheme.secondaryContainer.withValues(alpha: 0.6),
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(Icons.auto_awesome_mosaic_outlined,
                                size: 13, color: scheme.onSecondaryContainer),
                            const SizedBox(width: 5),
                            Flexible(
                              child: Text(
                                memory.events.first.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: scheme.onSecondaryContainer,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _SourceTypeChip extends StatelessWidget {
  const _SourceTypeChip({required this.sourceType});

  final String sourceType;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: scheme.primary.withValues(alpha: 0.1),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Text(
        sourceType.toUpperCase(),
        style: TextStyle(
          fontSize: 10,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.5,
          color: scheme.primary,
        ),
      ),
    );
  }
}
