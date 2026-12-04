import 'package:dio/dio.dart';

import '../constants/api_constants.dart';

/// Shared HTTP client wrapper around Dio for LifeCache backend communication.
class ApiClient {
  ApiClient({String? baseUrl, String? userId})
      : _dio = Dio(
          BaseOptions(
            baseUrl: baseUrl ?? ApiConstants.defaultBaseUrl,
            connectTimeout: const Duration(seconds: 15),
            receiveTimeout: const Duration(seconds: 120),
            headers: {
              'Accept': 'application/json',
              if (userId != null && userId.isNotEmpty) 'X-User-Id': userId,
            },
          ),
        );

  final Dio _dio;

  Dio get dio => _dio;

  String get baseUrl => _dio.options.baseUrl;

  /// Root origin (without trailing `/api`) used when resolving relative `file_url` paths.
  String get serverOrigin {
    final trimmed = baseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    if (trimmed.endsWith('/api')) {
      return trimmed.substring(0, trimmed.length - 4);
    }
    return trimmed;
  }

  Map<String, String> get authHeaders {
    final uid = _dio.options.headers['X-User-Id'];
    if (uid is String && uid.isNotEmpty) {
      return {'X-User-Id': uid};
    }
    return const {};
  }

  void updateConfig({String? baseUrl, String? userId}) {
    if (baseUrl != null && baseUrl.trim().isNotEmpty) {
      _dio.options.baseUrl = baseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    }
    if (userId != null && userId.trim().isNotEmpty) {
      _dio.options.headers['X-User-Id'] = userId.trim();
    }
  }

  String resolveMediaUrl(String fileUrl) {
    if (fileUrl.startsWith('http://') || fileUrl.startsWith('https://')) {
      return fileUrl;
    }
    return '$serverOrigin$fileUrl';
  }

  Future<Map<String, dynamic>> checkHealth() async {
    final response = await _dio.get<Map<String, dynamic>>(ApiConstants.health);
    return response.data ?? <String, dynamic>{};
  }
}
