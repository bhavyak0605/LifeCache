import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import '../../models/assistant_model.dart';
import '../../providers/app_providers.dart';

class AssistantScreen extends ConsumerStatefulWidget {
  const AssistantScreen({super.key});

  @override
  ConsumerState<AssistantScreen> createState() => _AssistantScreenState();
}

class _AssistantScreenState extends ConsumerState<AssistantScreen> {
  final TextEditingController _controller = TextEditingController();

  static const _suggestions = [
    'What happened during my college event last February?',
    'Which restaurant did I visit after my college event?',
    'Which people or organizations appear in these event records?',
    'Show me the photographs from my college event.',
  ];

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit([String? preset]) {
    final q = (preset ?? _controller.text).trim();
    if (q.isEmpty) return;
    if (preset == null) _controller.clear();
    ref.read(assistantProvider.notifier).ask(q);
  }

  @override
  Widget build(BuildContext context) {
    final turns = ref.watch(assistantProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Memory Assistant'),
        actions: [
          if (turns.isNotEmpty)
            IconButton(
              tooltip: 'Clear conversation',
              onPressed: () => ref.read(assistantProvider.notifier).clear(),
              icon: const Icon(Icons.delete_sweep_outlined),
            ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: turns.isEmpty
                ? ListView(
                    padding: const EdgeInsets.all(20),
                    children: [
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Icon(Icons.verified_user_outlined, color: scheme.primary),
                                  const SizedBox(width: 8),
                                  Text(
                                    'Evidence-Grounded Memory Recall',
                                    style: theme.textTheme.titleSmall?.copyWith(
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 8),
                              Text(
                                'Every answer is grounded in your imported photos, screenshots, documents, and notes. When evidence is missing, LifeCache says so explicitly.',
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: scheme.onSurfaceVariant,
                                  height: 1.45,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 20),
                      Text(
                        'Suggested Questions',
                        style: theme.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 10),
                      ..._suggestions.map(
                        (s) => Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Card(
                            child: ListTile(
                              leading: Icon(Icons.auto_awesome_outlined, color: scheme.primary),
                              title: Text(s, style: theme.textTheme.bodyMedium),
                              trailing: const Icon(Icons.arrow_forward_ios, size: 14),
                              onTap: () => _submit(s),
                            ),
                          ),
                        ),
                      ),
                    ],
                  )
                : ListView.separated(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 20),
                    itemCount: turns.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 16),
                    itemBuilder: (context, idx) {
                      final turn = turns[idx];
                      return _TurnCard(turn: turn);
                    },
                  ),
          ),
          SafeArea(
            top: false,
            child: Container(
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
              decoration: BoxDecoration(
                color: theme.scaffoldBackgroundColor,
                border: Border(
                  top: BorderSide(color: scheme.outlineVariant.withValues(alpha: 0.4)),
                ),
              ),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _controller,
                      textInputAction: TextInputAction.send,
                      onSubmitted: (_) => _submit(),
                      decoration: const InputDecoration(
                        hintText: 'Ask about your past events or memories...',
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  FilledButton(
                    onPressed: () => _submit(),
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.all(15),
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                    ),
                    child: const Icon(Icons.send_rounded),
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

class _TurnCard extends StatelessWidget {
  const _TurnCard({required this.turn});

  final AssistantTurn turn;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Align(
          alignment: Alignment.centerRight,
          child: Container(
            constraints: const BoxConstraints(maxWidth: 320),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              color: scheme.primary,
              borderRadius: BorderRadius.circular(14),
            ),
            child: Text(
              turn.question,
              style: TextStyle(color: scheme.onPrimary, fontWeight: FontWeight.w500),
            ),
          ),
        ),
        const SizedBox(height: 10),
        if (turn.isLoading)
          const Card(
            child: Padding(
              padding: EdgeInsets.all(18),
              child: Row(
                children: [
                  SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
                  SizedBox(width: 12),
                  Text('Searching memories and verifying evidence...'),
                ],
              ),
            ),
          )
        else if (turn.error != null)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Text(turn.error!, style: TextStyle(color: scheme.error)),
            ),
          )
        else if (turn.response != null)
          _AnswerPanel(answer: turn.response!),
      ],
    );
  }
}

class _AnswerPanel extends StatelessWidget {
  const _AnswerPanel({required this.answer});

  final AssistantAnswerModel answer;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  answer.sufficientEvidence
                      ? Icons.verified_outlined
                      : Icons.info_outline_rounded,
                  size: 18,
                  color: answer.sufficientEvidence ? const Color(0xFF1B7F5C) : scheme.secondary,
                ),
                const SizedBox(width: 8),
                Text(
                  answer.sufficientEvidence
                      ? 'Grounded in Evidence'
                      : 'Insufficient Evidence',
                  style: theme.textTheme.labelLarge?.copyWith(
                    fontWeight: FontWeight.w700,
                    color: answer.sufficientEvidence
                        ? const Color(0xFF1B7F5C)
                        : scheme.secondary,
                  ),
                ),
                const Spacer(),
                Text(
                  answer.generationMode == 'ollama' ? 'Ollama' : 'Evidence Engine',
                  style: theme.textTheme.labelSmall?.copyWith(color: scheme.onSurfaceVariant),
                ),
              ],
            ),
            const SizedBox(height: 10),
            SelectableText(
              answer.answer,
              style: theme.textTheme.bodyMedium?.copyWith(height: 1.45),
            ),
            if (answer.inferences.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text(
                'Inferred Event Context',
                style: theme.textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w700,
                  color: scheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: 4),
              ...answer.inferences.map(
                (inf) => Text(
                  '• $inf',
                  style: theme.textTheme.bodySmall?.copyWith(color: scheme.onSurfaceVariant),
                ),
              ),
            ],
            if (answer.citations.isNotEmpty) ...[
              const SizedBox(height: 14),
              Text(
                'Supporting Memories (${answer.citations.length})',
                style: theme.textTheme.labelLarge?.copyWith(fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 8),
              ...answer.citations.asMap().entries.map((entry) {
                final idx = entry.key + 1;
                final cit = entry.value;
                final dateStr = cit.capturedAt != null
                    ? DateFormat('MMM d, y').format(cit.capturedAt!)
                    : '';
                return Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(12),
                    onTap: () => context.push('/memories/${cit.memoryId}'),
                    child: Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: scheme.primaryContainer.withValues(alpha: 0.25),
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Row(
                        children: [
                          CircleAvatar(
                            radius: 14,
                            backgroundColor: scheme.primary,
                            child: Text(
                              'M$idx',
                              style: TextStyle(
                                fontSize: 10,
                                fontWeight: FontWeight.w700,
                                color: scheme.onPrimary,
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  '${cit.fileName}${dateStr.isNotEmpty ? ' • $dateStr' : ''}',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.labelMedium?.copyWith(
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  cit.excerpt,
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: theme.textTheme.bodySmall?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const Icon(Icons.open_in_new, size: 16),
                        ],
                      ),
                    ),
                  ),
                );
              }),
            ],
          ],
        ),
      ),
    );
  }
}
