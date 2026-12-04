import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../core/constants/api_constants.dart';
import '../core/network/api_client.dart';
import '../models/assistant_model.dart';
import '../models/event_model.dart';
import '../models/memory_model.dart';
import '../services/lifecache_api_service.dart';

class AppSettingsState {
  const AppSettingsState({
    required this.baseUrl,
    required this.userId,
    required this.themeMode,
    required this.onboardingComplete,
    this.initialized = false,
  });

  final String baseUrl;
  final String userId;
  final ThemeMode themeMode;
  final bool onboardingComplete;
  final bool initialized;

  AppSettingsState copyWith({
    String? baseUrl,
    String? userId,
    ThemeMode? themeMode,
    bool? onboardingComplete,
    bool? initialized,
  }) {
    return AppSettingsState(
      baseUrl: baseUrl ?? this.baseUrl,
      userId: userId ?? this.userId,
      themeMode: themeMode ?? this.themeMode,
      onboardingComplete: onboardingComplete ?? this.onboardingComplete,
      initialized: initialized ?? this.initialized,
    );
  }
}

class SettingsNotifier extends StateNotifier<AppSettingsState> {
  SettingsNotifier()
    : super(
        AppSettingsState(
          baseUrl: ApiConstants.defaultBaseUrl,
          userId: 'local-demo-user',
          themeMode: ThemeMode.system,
          onboardingComplete: false,
        ),
      ) {
    _load();
  }

  static const _kBaseUrlKey = 'lifecache_base_url';
  static const _kUserIdKey = 'lifecache_user_id';
  static const _kThemeModeKey = 'lifecache_theme_mode';
  static const _kOnboardingKey = 'lifecache_onboarding_complete';

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final savedUrl =
        prefs.getString(_kBaseUrlKey) ?? ApiConstants.defaultBaseUrl;
    final savedUser = prefs.getString(_kUserIdKey) ?? 'local-demo-user';
    final savedThemeIdx = prefs.getInt(_kThemeModeKey) ?? 0;
    final onboarded = prefs.getBool(_kOnboardingKey) ?? false;

    state = state.copyWith(
      baseUrl: savedUrl,
      userId: savedUser,
      themeMode: ThemeMode.values[savedThemeIdx.clamp(0, 2)],
      onboardingComplete: onboarded,
      initialized: true,
    );
  }

  Future<void> setBaseUrl(String url) async {
    final cleaned = url.trim().replaceAll(RegExp(r'/+$'), '');
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kBaseUrlKey, cleaned);
    state = state.copyWith(baseUrl: cleaned);
  }

  Future<void> setUserId(String userId) async {
    final cleaned = userId.trim();
    if (cleaned.isEmpty) return;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_kUserIdKey, cleaned);
    state = state.copyWith(userId: cleaned);
  }

  Future<void> setThemeMode(ThemeMode mode) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setInt(_kThemeModeKey, mode.index);
    state = state.copyWith(themeMode: mode);
  }

  Future<void> completeOnboarding() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_kOnboardingKey, true);
    state = state.copyWith(onboardingComplete: true);
  }
}

final settingsProvider =
    StateNotifierProvider<SettingsNotifier, AppSettingsState>((ref) {
      return SettingsNotifier();
    });

final apiClientProvider = Provider<ApiClient>((ref) {
  final settings = ref.watch(settingsProvider);
  return ApiClient(baseUrl: settings.baseUrl, userId: settings.userId);
});

final apiServiceProvider = Provider<LifeCacheApiService>((ref) {
  return LifeCacheApiService(ref.watch(apiClientProvider));
});

final healthStatusProvider = FutureProvider<Map<String, dynamic>>((ref) async {
  return ref.watch(apiServiceProvider).checkHealth();
});

class MemoriesNotifier extends AsyncNotifier<List<MemoryModel>> {
  @override
  Future<List<MemoryModel>> build() async {
    return ref.watch(apiServiceProvider).fetchMemories();
  }

  Future<void> refresh() async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(
      () => ref.read(apiServiceProvider).fetchMemories(),
    );
  }

  Future<void> deleteMemory(String id) async {
    await ref.read(apiServiceProvider).deleteMemory(id);
    await refresh();
    await ref.read(eventsProvider.notifier).refresh();
  }

  Future<void> reprocessMemory(String id) async {
    await ref.read(apiServiceProvider).reprocessMemory(id);
    await refresh();
  }

  Future<int> deleteAll() async {
    final count = await ref.read(apiServiceProvider).deleteAllMemories();
    await refresh();
    await ref.read(eventsProvider.notifier).refresh();
    return count;
  }
}

final memoriesProvider =
    AsyncNotifierProvider<MemoriesNotifier, List<MemoryModel>>(
      MemoriesNotifier.new,
    );

class EventsNotifier extends AsyncNotifier<List<EventModel>> {
  @override
  Future<List<EventModel>> build() async {
    return ref.watch(apiServiceProvider).fetchEvents();
  }

  Future<void> refresh() async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(
      () => ref.read(apiServiceProvider).fetchEvents(),
    );
  }

  Future<void> reconstruct({bool forceRebuild = false}) async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(
      () => ref
          .read(apiServiceProvider)
          .reconstructEvents(forceRebuild: forceRebuild),
    );
    await ref.read(memoriesProvider.notifier).refresh();
  }

  Future<void> seedDemo() async {
    await ref.read(apiServiceProvider).seedDemoDataset();
    await refresh();
    await ref.read(memoriesProvider.notifier).refresh();
  }
}

final eventsProvider = AsyncNotifierProvider<EventsNotifier, List<EventModel>>(
  EventsNotifier.new,
);

class AssistantTurn {
  const AssistantTurn({
    required this.question,
    this.response,
    this.error,
    this.isLoading = false,
  });

  final String question;
  final AssistantAnswerModel? response;
  final String? error;
  final bool isLoading;
}

class AssistantNotifier extends StateNotifier<List<AssistantTurn>> {
  AssistantNotifier(this._ref) : super(const []);

  final Ref _ref;

  Future<void> ask(String question) async {
    final trimmed = question.trim();
    if (trimmed.isEmpty) return;

    state = [...state, AssistantTurn(question: trimmed, isLoading: true)];
    final targetIndex = state.length - 1;

    try {
      final answer = await _ref.read(apiServiceProvider).askAssistant(trimmed);
      final updated = [...state];
      updated[targetIndex] = AssistantTurn(question: trimmed, response: answer);
      state = updated;
    } catch (e) {
      final updated = [...state];
      updated[targetIndex] = AssistantTurn(
        question: trimmed,
        error: 'Could not reach LifeCache assistant: $e',
      );
      state = updated;
    }
  }

  void clear() {
    state = const [];
  }
}

final assistantProvider =
    StateNotifierProvider<AssistantNotifier, List<AssistantTurn>>((ref) {
      return AssistantNotifier(ref);
    });
