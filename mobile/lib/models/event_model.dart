import 'memory_model.dart';

class EventEvidenceItem {
  const EventEvidenceItem({
    required this.signal,
    required this.detail,
    required this.score,
  });

  final String signal;
  final String detail;
  final double score;

  factory EventEvidenceItem.fromJson(Map<String, dynamic> json) {
    return EventEvidenceItem(
      signal: json['signal'] as String? ?? 'signal',
      detail: json['detail'] as String? ?? '',
      score: (json['score'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

class EventMemoryLink {
  const EventMemoryLink({
    required this.memory,
    required this.relevanceScore,
  });

  final MemoryModel memory;
  final double relevanceScore;

  factory EventMemoryLink.fromJson(Map<String, dynamic> json) {
    return EventMemoryLink(
      memory: MemoryModel.fromJson(json['memory'] as Map<String, dynamic>),
      relevanceScore: (json['relevance_score'] as num?)?.toDouble() ?? 1.0,
    );
  }
}

class EventModel {
  const EventModel({
    required this.id,
    required this.userId,
    required this.title,
    required this.summary,
    this.startTime,
    this.endTime,
    this.location,
    required this.confidence,
    required this.confidenceLabel,
    required this.confidenceNote,
    required this.evidence,
    required this.isUserEdited,
    required this.memoryCount,
    required this.memories,
    required this.createdAt,
    required this.updatedAt,
  });

  final String id;
  final String userId;
  final String title;
  final String summary;
  final DateTime? startTime;
  final DateTime? endTime;
  final String? location;
  final double confidence;
  final String confidenceLabel;
  final String confidenceNote;
  final List<EventEvidenceItem> evidence;
  final bool isUserEdited;
  final int memoryCount;
  final List<EventMemoryLink> memories;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory EventModel.fromJson(Map<String, dynamic> json) {
    return EventModel(
      id: json['id'] as String,
      userId: json['user_id'] as String? ?? '',
      title: json['title'] as String? ?? 'Untitled Event',
      summary: json['summary'] as String? ?? '',
      startTime: json['start_time'] != null
          ? DateTime.tryParse(json['start_time'] as String)?.toLocal()
          : null,
      endTime: json['end_time'] != null
          ? DateTime.tryParse(json['end_time'] as String)?.toLocal()
          : null,
      location: json['location'] as String?,
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.0,
      confidenceLabel: json['confidence_label'] as String? ?? 'low',
      confidenceNote: json['confidence_note'] as String? ?? '',
      evidence: ((json['evidence'] as List<dynamic>?) ?? const [])
          .map((e) => EventEvidenceItem.fromJson(e as Map<String, dynamic>))
          .toList(),
      isUserEdited: json['is_user_edited'] as bool? ?? false,
      memoryCount: (json['memory_count'] as num?)?.toInt() ?? 0,
      memories: ((json['memories'] as List<dynamic>?) ?? const [])
          .map((e) => EventMemoryLink.fromJson(e as Map<String, dynamic>))
          .toList(),
      createdAt: DateTime.parse(json['created_at'] as String).toLocal(),
      updatedAt: DateTime.parse(json['updated_at'] as String).toLocal(),
    );
  }
}
