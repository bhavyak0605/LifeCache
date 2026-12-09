/// Data models representing memories returned by the LifeCache backend.
class MemoryEventTag {
  const MemoryEventTag({
    required this.eventId,
    required this.title,
    required this.relevanceScore,
  });

  final String eventId;
  final String title;
  final double relevanceScore;

  factory MemoryEventTag.fromJson(Map<String, dynamic> json) {
    return MemoryEventTag(
      eventId: json['event_id'] as String? ?? '',
      title: json['title'] as String? ?? '',
      relevanceScore: (json['relevance_score'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class MemoryModel {
  const MemoryModel({
    required this.id,
    required this.userId,
    required this.sourceType,
    required this.fileName,
    required this.mimeType,
    required this.fileSizeBytes,
    this.content,
    this.extractedText,
    this.imageDescription,
    this.capturedAt,
    this.latitude,
    this.longitude,
    this.locationName,
    required this.hasTextEmbedding,
    required this.hasImageEmbedding,
    required this.metadata,
    required this.processingStatus,
    this.processingError,
    required this.fileUrl,
    required this.events,
    required this.createdAt,
    required this.updatedAt,
  });

  final String id;
  final String userId;
  final String sourceType;
  final String fileName;
  final String mimeType;
  final int fileSizeBytes;
  final String? content;
  final String? extractedText;
  final String? imageDescription;
  final DateTime? capturedAt;
  final double? latitude;
  final double? longitude;

  /// Human place name such as "Pune, Maharashtra" (null when unknown).
  final String? locationName;
  final bool hasTextEmbedding;
  final bool hasImageEmbedding;
  final Map<String, dynamic> metadata;
  final String processingStatus;
  final String? processingError;
  final String fileUrl;
  final List<MemoryEventTag> events;
  final DateTime createdAt;
  final DateTime updatedAt;

  bool get isVisual => sourceType == 'photo' || sourceType == 'screenshot';

  DateTime get effectiveDate => capturedAt ?? createdAt;

  String get displaySnippet {
    final candidate = (content ?? extractedText ?? imageDescription ?? '').trim();
    if (candidate.isNotEmpty) {
      return candidate.replaceAll(RegExp(r'\s+'), ' ');
    }
    return fileName;
  }

  factory MemoryModel.fromJson(Map<String, dynamic> json) {
    return MemoryModel(
      id: json['id'] as String,
      userId: json['user_id'] as String? ?? '',
      sourceType: json['source_type'] as String? ?? 'document',
      fileName: json['file_name'] as String? ?? '',
      mimeType: json['mime_type'] as String? ?? 'application/octet-stream',
      fileSizeBytes: (json['file_size_bytes'] as num?)?.toInt() ?? 0,
      content: json['content'] as String?,
      extractedText: json['extracted_text'] as String?,
      imageDescription: json['image_description'] as String?,
      capturedAt: json['captured_at'] != null
          ? DateTime.tryParse(json['captured_at'] as String)?.toLocal()
          : null,
      latitude: (json['latitude'] as num?)?.toDouble(),
      longitude: (json['longitude'] as num?)?.toDouble(),
      locationName: json['location_name'] as String?,
      hasTextEmbedding: json['has_text_embedding'] as bool? ?? false,
      hasImageEmbedding: json['has_image_embedding'] as bool? ?? false,
      metadata: (json['metadata'] as Map<String, dynamic>?) ?? <String, dynamic>{},
      processingStatus: json['processing_status'] as String? ?? 'pending',
      processingError: json['processing_error'] as String?,
      fileUrl: json['file_url'] as String? ?? '',
      events: ((json['events'] as List<dynamic>?) ?? const [])
          .map((e) => MemoryEventTag.fromJson(e as Map<String, dynamic>))
          .toList(),
      createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
      updatedAt: DateTime.parse(json['updated_at'] as String).toLocal(),
    );
  }
}

class MemoryUploadResultItem {
  const MemoryUploadResultItem({
    required this.fileName,
    required this.status,
    this.memory,
    this.error,
  });

  final String fileName;
  final String status;
  final MemoryModel? memory;
  final String? error;

  factory MemoryUploadResultItem.fromJson(Map<String, dynamic> json) {
    return MemoryUploadResultItem(
      fileName: json['file_name'] as String? ?? 'unknown',
      status: json['status'] as String? ?? 'failed',
      memory: json['memory'] != null
          ? MemoryModel.fromJson(json['memory'] as Map<String, dynamic>)
          : null,
      error: json['error'] as String?,
    );
  }
}
