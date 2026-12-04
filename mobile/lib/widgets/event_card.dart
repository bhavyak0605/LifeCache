import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../models/event_model.dart';

class EventCard extends StatelessWidget {
  const EventCard({
    super.key,
    required this.event,
    required this.onTap,
  });

  final EventModel event;
  final VoidCallback onTap;

  Color _confidenceColor(ColorScheme scheme) {
    switch (event.confidenceLabel) {
      case 'high':
        return const Color(0xFF1B7F5C);
      case 'medium':
        return const Color(0xFFD9822B);
      default:
        return scheme.outline;
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final confColor = _confidenceColor(scheme);

    String dateLabel = 'Date unknown';
    if (event.startTime != null) {
      dateLabel = DateFormat('MMM d, y').format(event.startTime!);
    }

    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: Text(
                      event.title,
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                        letterSpacing: -0.2,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
                    decoration: BoxDecoration(
                      color: confColor.withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(20),
                    ),
                    child: Text(
                      '${event.confidenceLabel.toUpperCase()} MATCH',
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                        color: confColor,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 14,
                runSpacing: 6,
                children: [
                  _MetaInline(icon: Icons.calendar_today_outlined, text: dateLabel),
                  if (event.location != null && event.location!.isNotEmpty)
                    _MetaInline(icon: Icons.place_outlined, text: event.location!),
                  _MetaInline(
                    icon: Icons.collections_bookmark_outlined,
                    text: '${event.memoryCount} ${event.memoryCount == 1 ? 'memory' : 'memories'}',
                  ),
                ],
              ),
              if (event.summary.isNotEmpty) ...[
                const SizedBox(height: 10),
                Text(
                  event.summary,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodySmall?.copyWith(
                    color: scheme.onSurfaceVariant,
                    height: 1.4,
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

class _MetaInline extends StatelessWidget {
  const _MetaInline({required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(icon, size: 14, color: scheme.onSurfaceVariant),
        const SizedBox(width: 4),
        Text(
          text,
          style: Theme.of(context).textTheme.labelMedium?.copyWith(
                color: scheme.onSurfaceVariant,
              ),
        ),
      ],
    );
  }
}
