import 'package:flutter/foundation.dart';

/// API endpoint and base URL constants for LifeCache.
class ApiConstants {
  ApiConstants._();

  // Android emulator uses 10.0.2.2; Web/Desktop and ADB-reversed devices use 127.0.0.1.
  static String get defaultBaseUrl {
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000/api';
    }
    return localHostBaseUrl;
  }

  static const String localHostBaseUrl = 'http://127.0.0.1:8000/api';

  static const String health = '/health';
  static const String memories = '/memories';
  static const String memoriesUpload = '/memories/upload';
  static const String events = '/events';
  static const String eventsReconstruct = '/events/reconstruct';
  static const String search = '/search';
  static const String assistantAsk = '/assistant/ask';
}
