import 'event_model.dart';

class CitationItem {
  const CitationItem({
    required this.memoryId,
    required this.fileName,
    required this.sourceType,
    this.capturedAt,
    required this.excerpt,
    required this.relevanceScore,
    required this.fileUrl,
    this.eventId,
    this.eventTitle,
  });

  final String memoryId;
  final String fileName;
  final String sourceType;
  final DateTime? capturedAt;
  final String excerpt;
  final double relevanceScore;
  final String fileUrl;
  final String? eventId;
  final String? eventTitle;

  factory CitationItem.fromJson(Map<String, dynamic> json) {
    return CitationItem(
      memoryId: json['memory_id'] as String,
      fileName: json['file_name'] as String? ?? '',
      sourceType: json['source_type'] as String? ?? 'note',
      capturedAt: json['captured_at'] != null
          ? DateTime.tryParse(json['captured_at'] as String)?.toLocal()
          : null,
      excerpt: json['excerpt'] as String? ?? '',
      relevanceScore: (json['relevance_score'] as num?)?.toDouble() ?? 0.0,
      fileUrl: json['file_url'] as String? ?? '',
      eventId: json['event_id'] as String?,
      eventTitle: json['event_title'] as String?,
    );
  }
}

class AssistantAnswerModel {
  const AssistantAnswerModel({
    required this.question,
    required this.answer,
    required this.sufficientEvidence,
    required this.evidenceStatus,
    required this.generationMode,
    required this.confirmedFacts,
    required this.inferences,
    required this.citations,
    required this.relatedEvents,
  });

  final String question;
  final String answer;
  final bool sufficientEvidence;
  final String evidenceStatus;
  final String generationMode;
  final List<String> confirmedFacts;
  final List<String> inferences;
  final List<CitationItem> citations;
  final List<EventModel> relatedEvents;

  factory AssistantAnswerModel.fromJson(Map<String, dynamic> json) {
    return AssistantAnswerModel(
      question: json['question'] as String? ?? '',
      answer: json['answer'] as String? ?? '',
      sufficientEvidence: json['sufficient_evidence'] as bool? ?? false,
      evidenceStatus: json['evidence_status'] as String? ?? 'insufficient_evidence',
      generationMode: json['generation_mode'] as String? ?? 'deterministic_grounded',
      confirmedFacts: ((json['confirmed_facts'] as List<dynamic>?) ?? const [])
          .map((e) => e.toString())
          .toList(),
      inferences: ((json['inferences'] as List<dynamic>?) ?? const [])
          .map((e) => e.toString())
          .toList(),
      citations: ((json['citations'] as List<dynamic>?) ?? const [])
          .map((e) => CitationItem.fromJson(e as Map<String, dynamic>))
          .toList(),
      relatedEvents: ((json['related_events'] as List<dynamic>?) ?? const [])
          .map((e) => EventModel.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }
}
