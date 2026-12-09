import 'dart:typed_data';
import 'package:dio/dio.dart';

import '../core/constants/api_constants.dart';
import '../core/network/api_client.dart';
import '../models/assistant_model.dart';
import '../models/event_model.dart';
import '../models/memory_model.dart';

/// Service layer wrapping all LifeCache FastAPI REST endpoints.
class LifeCacheApiService {
  LifeCacheApiService(this._client);

  final ApiClient _client;

  ApiClient get client => _client;

  Future<Map<String, dynamic>> checkHealth() => _client.checkHealth();

  Future<List<MemoryModel>> fetchMemories({
    String? sourceType,
    String? processingStatus,
  }) async {
    final response = await _client.dio.get<Map<String, dynamic>>(
      ApiConstants.memories,
      queryParameters: {
        if (sourceType != null && sourceType.isNotEmpty) 'source_type': sourceType,
        if (processingStatus != null && processingStatus.isNotEmpty)
          'processing_status': processingStatus,
        'limit': 200,
      },
    );
    final items = (response.data?['items'] as List<dynamic>?) ?? const [];
    return items.map((e) => MemoryModel.fromJson(e as Map<String, dynamic>)).toList();
  }

  /// Real total number of stored memories (the list endpoint is capped at 200 items).
  Future<int> fetchMemoryCount() async {
    final response = await _client.dio.get<Map<String, dynamic>>(
      ApiConstants.memories,
      queryParameters: {'limit': 1, 'processing_status': 'completed'},
    );
    return (response.data?['total'] as num?)?.toInt() ?? 0;
  }

  /// Removes photos/screenshots that were imported without a real capture date (they only had
  /// the import time), so they can be re-imported with their true date.
  Future<int> deleteUndatedPhotos() async {
    final response = await _client.dio.delete<Map<String, dynamic>>(
      '${ApiConstants.memories}/undated-photos',
    );
    return (response.data?['deleted_memories'] as num?)?.toInt() ?? 0;
  }

  /// Removes memories whose processing failed (they hold no usable data).
  Future<int> deleteFailedMemories() async {
    final response = await _client.dio.delete<Map<String, dynamic>>(
      '${ApiConstants.memories}/failed',
    );
    return (response.data?['deleted_memories'] as num?)?.toInt() ?? 0;
  }

  /// Asks the server which of these gallery asset ids it really has stored right now.
  /// Throws if the server is an older version without this endpoint.
  Future<Set<String>> fetchKnownAssets(List<String> assetIds) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      '${ApiConstants.memories}/known-assets',
      data: {'asset_ids': assetIds},
    );
    final known = (response.data?['known'] as List<dynamic>?) ?? const [];
    return known.map((e) => e.toString()).toSet();
  }

  /// Uploads one gallery photo (already downscaled) together with the device-reported
  /// capture time and GPS. The server only uses those when the file has no EXIF of its own,
  /// and uses [assetId] to skip photos it already has.
  Future<bool> uploadGalleryPhoto({
    required Uint8List bytes,
    required String fileName,
    required String assetId,
    required DateTime takenAt,
    required String timeSource, // 'device_exif' (read from the photo) or 'gallery'
    double? latitude,
    double? longitude,
  }) async {
    final formData = FormData.fromMap({
      'files': MultipartFile.fromBytes(bytes, filename: fileName),
      'asset_id': assetId,
      // Local wall-clock time without an offset, matching how EXIF times are stored.
      'device_captured_at': takenAt.toLocal().toIso8601String(),
      'device_time_source': timeSource,
      if (latitude != null) 'device_latitude': latitude.toString(),
      if (longitude != null) 'device_longitude': longitude.toString(),
    });
    final response = await _client.dio.post<Map<String, dynamic>>(
      ApiConstants.memoriesUpload,
      data: formData,
      options: Options(
        sendTimeout: const Duration(minutes: 2),
        receiveTimeout: const Duration(minutes: 3),
      ),
    );
    final results = (response.data?['results'] as List<dynamic>?) ?? const [];
    if (results.isEmpty) throw Exception('Server returned no result for the upload.');
    final first = results.first as Map<String, dynamic>;
    if (first['status'] == 'completed') return true;
    throw Exception((first['error'] ?? 'Server could not process this photo.').toString());
  }

  Future<MemoryModel> fetchMemory(String memoryId) async {
    final response = await _client.dio.get<Map<String, dynamic>>(
      '${ApiConstants.memories}/$memoryId',
    );
    return MemoryModel.fromJson(response.data!);
  }

  Future<List<MemoryUploadResultItem>> uploadFiles(
    List<({String name, Uint8List bytes})> files, {
    String? noteText,
    void Function(int sent, int total)? onProgress,
  }) async {
    final formData = FormData();
    for (final file in files) {
      formData.files.add(
        MapEntry(
          'files',
          MultipartFile.fromBytes(file.bytes, filename: file.name),
        ),
      );
    }
    if (noteText != null && noteText.trim().isNotEmpty) {
      formData.fields.add(MapEntry('note_text', noteText.trim()));
    }

    final response = await _client.dio.post<Map<String, dynamic>>(
      ApiConstants.memoriesUpload,
      data: formData,
      onSendProgress: onProgress,
    );
    final results = (response.data?['results'] as List<dynamic>?) ?? const [];
    return results
        .map((e) => MemoryUploadResultItem.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<MemoryModel> createNote({
    required String title,
    required String content,
    DateTime? capturedAt,
  }) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      '${ApiConstants.memories}/note',
      data: {
        'title': title,
        'content': content,
        if (capturedAt != null) 'captured_at': capturedAt.toUtc().toIso8601String(),
      },
    );
    return MemoryModel.fromJson(response.data!);
  }

  Future<MemoryModel> reprocessMemory(String memoryId) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      '${ApiConstants.memories}/$memoryId/reprocess',
    );
    return MemoryModel.fromJson(response.data!);
  }

  Future<void> deleteMemory(String memoryId) async {
    await _client.dio.delete('${ApiConstants.memories}/$memoryId');
  }

  Future<int> deleteAllMemories() async {
    final response = await _client.dio.delete<Map<String, dynamic>>(ApiConstants.memories);
    return (response.data?['deleted_memories'] as num?)?.toInt() ?? 0;
  }

  Future<List<EventModel>> fetchEvents() async {
    final response = await _client.dio.get<Map<String, dynamic>>(ApiConstants.events);
    final items = (response.data?['items'] as List<dynamic>?) ?? const [];
    return items.map((e) => EventModel.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<EventModel> fetchEvent(String eventId) async {
    final response = await _client.dio.get<Map<String, dynamic>>(
      '${ApiConstants.events}/$eventId',
    );
    return EventModel.fromJson(response.data!);
  }

  Future<List<EventModel>> reconstructEvents({bool forceRebuild = false}) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      ApiConstants.eventsReconstruct,
      data: {'force_rebuild': forceRebuild},
    );
    final events = (response.data?['events'] as List<dynamic>?) ?? const [];
    return events.map((e) => EventModel.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<EventModel> updateEvent(
    String eventId, {
    String? title,
    String? summary,
    String? location,
    DateTime? startTime,
    DateTime? endTime,
    List<String>? memoryIds,
  }) async {
    final response = await _client.dio.patch<Map<String, dynamic>>(
      '${ApiConstants.events}/$eventId',
      data: {
        'title': ?title,
        'summary': ?summary,
        'location': ?location,
        if (startTime != null) 'start_time': startTime.toUtc().toIso8601String(),
        if (endTime != null) 'end_time': endTime.toUtc().toIso8601String(),
        'memory_ids': ?memoryIds,
      },
    );
    return EventModel.fromJson(response.data!);
  }

  Future<EventModel> mergeEvents(
    String targetEventId, {
    required List<String> sourceEventIds,
    String? title,
  }) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      '${ApiConstants.events}/$targetEventId/merge',
      data: {
        'source_event_ids': sourceEventIds,
        if (title != null && title.trim().isNotEmpty) 'title': title.trim(),
      },
    );
    return EventModel.fromJson(response.data!);
  }

  Future<EventModel> splitEvent(
    String eventId, {
    required List<String> memoryIds,
    String? newTitle,
  }) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      '${ApiConstants.events}/$eventId/split',
      data: {
        'memory_ids': memoryIds,
        if (newTitle != null && newTitle.trim().isNotEmpty) 'new_title': newTitle.trim(),
      },
    );
    return EventModel.fromJson(response.data?['new_event'] as Map<String, dynamic>);
  }

  Future<AssistantAnswerModel> askAssistant(String question) async {
    final response = await _client.dio.post<Map<String, dynamic>>(
      ApiConstants.assistantAsk,
      data: {'question': question, 'top_k': 6, 'use_llm': true},
    );
    return AssistantAnswerModel.fromJson(response.data!);
  }

  Future<Map<String, dynamic>> seedDemoDataset() async {
    final response = await _client.dio.post<Map<String, dynamic>>('/demo/seed');
    return response.data ?? <String, dynamic>{};
  }
}
