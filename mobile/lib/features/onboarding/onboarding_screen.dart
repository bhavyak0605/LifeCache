import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../providers/app_providers.dart';
import '../../providers/scan_provider.dart';

class OnboardingScreen extends ConsumerStatefulWidget {
  const OnboardingScreen({super.key});

  @override
  ConsumerState<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends ConsumerState<OnboardingScreen> {
  final PageController _controller = PageController();
  int _page = 0;
  bool _busy = false;

  static const _slides = [
    (
      icon: Icons.photo_library_outlined,
      title: 'Organize your memories',
      subtitle:
          'Import photos, screenshots, PDFs, notes, and voice memos into one private, searchable memory archive.',
    ),
    (
      icon: Icons.auto_awesome_mosaic_outlined,
      title: 'Reconstruct your experiences',
      subtitle:
          'LifeCache connects time, semantics, shared people or places, and GPS to group scattered files into meaningful events.',
    ),
    (
      icon: Icons.manage_search_outlined,
      title: 'Ask questions about your past',
      subtitle:
          'Get concise, evidence-grounded answers backed by citations and direct access to the original photos and documents.',
    ),
    (
      icon: Icons.lock_open_outlined,
      title: 'Let LifeCache find your memories',
      subtitle:
          'Allow access to your photos and their location data and LifeCache builds your timeline automatically. It only reads what you allow, and it never guesses: if there is no data for a day, it says so. Chats can be added with WhatsApp "Export chat".',
    ),
  ];

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<void> _finish() async {
    await ref.read(settingsProvider.notifier).completeOnboarding();
    if (mounted) {
      context.go('/home');
    }
  }

  Future<void> _allowAndFinish() async {
    if (_busy) return;
    setState(() => _busy = true);
    final granted = await ref.read(scanProvider.notifier).enableAndStart();
    await ref.read(settingsProvider.notifier).completeOnboarding();
    if (!mounted) return;
    if (!granted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Photo access was not granted. You can still import files manually, or allow access later from Home.',
          ),
        ),
      );
    }
    context.go('/home');
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final isLastPage = _page == _slides.length - 1;

    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 16),
          child: Column(
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  Row(
                    children: [
                      Icon(Icons.memory_rounded, color: scheme.primary, size: 26),
                      const SizedBox(width: 8),
                      Text(
                        'LifeCache',
                        style: theme.textTheme.titleLarge?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                  TextButton(
                    onPressed: _finish,
                    child: const Text('Skip'),
                  ),
                ],
              ),
              Expanded(
                child: PageView.builder(
                  controller: _controller,
                  itemCount: _slides.length,
                  onPageChanged: (idx) => setState(() => _page = idx),
                  itemBuilder: (context, index) {
                    final slide = _slides[index];
                    return Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 8),
                      child: Column(
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Container(
                            width: 112,
                            height: 112,
                            decoration: BoxDecoration(
                              color: scheme.primaryContainer.withValues(alpha: 0.55),
                              borderRadius: BorderRadius.circular(28),
                            ),
                            child: Icon(slide.icon, size: 52, color: scheme.primary),
                          ),
                          const SizedBox(height: 36),
                          Text(
                            slide.title,
                            textAlign: TextAlign.center,
                            style: theme.textTheme.headlineSmall?.copyWith(
                              fontWeight: FontWeight.w700,
                              letterSpacing: -0.4,
                            ),
                          ),
                          const SizedBox(height: 14),
                          Text(
                            slide.subtitle,
                            textAlign: TextAlign.center,
                            style: theme.textTheme.bodyLarge?.copyWith(
                              color: scheme.onSurfaceVariant,
                              height: 1.5,
                            ),
                          ),
                        ],
                      ),
                    );
                  },
                ),
              ),
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: List.generate(
                  _slides.length,
                  (i) => AnimatedContainer(
                    duration: const Duration(milliseconds: 220),
                    margin: const EdgeInsets.symmetric(horizontal: 4),
                    width: _page == i ? 24 : 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: _page == i ? scheme.primary : scheme.outlineVariant,
                      borderRadius: BorderRadius.circular(8),
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 28),
              SizedBox(
                width: double.infinity,
                height: 52,
                child: FilledButton(
                  onPressed: _busy
                      ? null
                      : () {
                          if (!isLastPage) {
                            _controller.nextPage(
                              duration: const Duration(milliseconds: 280),
                              curve: Curves.easeOutCubic,
                            );
                          } else {
                            _allowAndFinish();
                          }
                        },
                  child: Text(
                    !isLastPage ? 'Continue' : (_busy ? 'Starting...' : 'Allow access & start'),
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                  ),
                ),
              ),
              if (isLastPage)
                TextButton(
                  onPressed: _busy ? null : _finish,
                  child: const Text('Not now, I will import files manually'),
                )
              else
                const SizedBox(height: 12),
            ],
          ),
        ),
      ),
    );
  }
}
