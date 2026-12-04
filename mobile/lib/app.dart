import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'core/theme/app_theme.dart';
import 'features/assistant/assistant_screen.dart';
import 'features/events/event_detail_screen.dart';
import 'features/events/events_screen.dart';
import 'features/home/home_screen.dart';
import 'features/memories/memory_detail_screen.dart';
import 'features/onboarding/onboarding_screen.dart';
import 'features/settings/settings_screen.dart';
import 'features/timeline/timeline_screen.dart';
import 'features/upload/import_screen.dart';
import 'providers/app_providers.dart';

class LifeCacheApp extends ConsumerStatefulWidget {
  const LifeCacheApp({super.key});

  @override
  ConsumerState<LifeCacheApp> createState() => _LifeCacheAppState();
}

class _LifeCacheAppState extends ConsumerState<LifeCacheApp> {
  late final GoRouter _router = GoRouter(
    initialLocation: '/onboarding',
    redirect: (context, state) {
      final settings = ref.read(settingsProvider);
      if (!settings.initialized) return null;
      final atOnboarding = state.matchedLocation == '/onboarding';
      if (settings.onboardingComplete && atOnboarding) {
        return '/home';
      }
      return null;
    },
    routes: [
      GoRoute(
        path: '/onboarding',
        builder: (_, _) => const OnboardingScreen(),
      ),
      ShellRoute(
        builder: (context, state, child) {
          return _MainShell(location: state.matchedLocation, child: child);
        },
        routes: [
          GoRoute(
            path: '/home',
            builder: (_, _) => const HomeScreen(),
          ),
          GoRoute(
            path: '/timeline',
            builder: (_, _) => const TimelineScreen(),
          ),
          GoRoute(
            path: '/events',
            builder: (_, _) => const EventsScreen(),
          ),
          GoRoute(
            path: '/assistant',
            builder: (_, _) => const AssistantScreen(),
          ),
        ],
      ),
      GoRoute(
        path: '/import',
        builder: (_, _) => const ImportScreen(),
      ),
      GoRoute(
        path: '/settings',
        builder: (_, _) => const SettingsScreen(),
      ),
      GoRoute(
        path: '/memories/:id',
        builder: (_, state) => MemoryDetailScreen(
          memoryId: state.pathParameters['id']!,
        ),
      ),
      GoRoute(
        path: '/events/:id',
        builder: (_, state) => EventDetailScreen(
          eventId: state.pathParameters['id']!,
        ),
      ),
    ],
  );

  @override
  Widget build(BuildContext context) {
    final settings = ref.watch(settingsProvider);
    return MaterialApp.router(
      title: 'LifeCache',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.light(),
      darkTheme: AppTheme.dark(),
      themeMode: settings.themeMode,
      routerConfig: _router,
    );
  }
}

class _MainShell extends StatelessWidget {
  const _MainShell({required this.location, required this.child});

  final String location;
  final Widget child;

  int _currentIndex() {
    if (location.startsWith('/timeline')) return 1;
    if (location.startsWith('/events')) return 2;
    if (location.startsWith('/assistant')) return 3;
    return 0;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: child,
      bottomNavigationBar: NavigationBar(
        selectedIndex: _currentIndex(),
        onDestinationSelected: (idx) {
          switch (idx) {
            case 0:
              context.go('/home');
              break;
            case 1:
              context.go('/timeline');
              break;
            case 2:
              context.go('/events');
              break;
            case 3:
              context.go('/assistant');
              break;
          }
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.home_outlined),
            selectedIcon: Icon(Icons.home_rounded),
            label: 'Home',
          ),
          NavigationDestination(
            icon: Icon(Icons.view_timeline_outlined),
            selectedIcon: Icon(Icons.view_timeline_rounded),
            label: 'Timeline',
          ),
          NavigationDestination(
            icon: Icon(Icons.auto_awesome_mosaic_outlined),
            selectedIcon: Icon(Icons.auto_awesome_mosaic_rounded),
            label: 'Events',
          ),
          NavigationDestination(
            icon: Icon(Icons.forum_outlined),
            selectedIcon: Icon(Icons.forum_rounded),
            label: 'Assistant',
          ),
        ],
      ),
    );
  }
}
