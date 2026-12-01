# LifeCache REST API Documentation

Interactive Swagger UI is served by FastAPI at `GET /docs` and OpenAPI JSON at `GET /openapi.json`.

All endpoints are prefixed with `/api`. When `REQUIRE_AUTH=true`, pass `Authorization: Bearer <supabase_jwt>`. In local dev mode (`REQUIRE_AUTH=false`), pass optional `X-User-Id` (defaults to `local-demo-user`).

---

## Health
- `GET /api/health` — Returns backend status, active database mode (`local_sqlite` or `supabase`), and AI availability.

## Memories
- `POST /api/memories/upload` — Multipart upload (`files`, optional `captured_at`, `note_text`). Validates extension/magic bytes/size, extracts EXIF/GPS/PDF/TXT/OCR metadata, generates 384-d text & 512-d CLIP image embeddings, and returns per-file `completed`/`failed` statuses.
- `POST /api/memories/note` — JSON body (`title`, `content`, optional `captured_at`, `latitude`, `longitude`).
- `GET /api/memories` — Lists user memories (`source_type`, `processing_status`, `event_id`, `limit`, `offset`).
- `GET /api/memories/{memory_id}` — Detailed memory metadata, entities, and linked events.
- `GET /api/memories/{memory_id}/file` — Streams private media file for the owning user.
- `POST /api/memories/{memory_id}/reprocess` — Retries metadata extraction and AI processing.
- `DELETE /api/memories/{memory_id}` — Deletes memory record, stored file, and orphaned events.
- `DELETE /api/memories` — Deletes all memories, events, and stored files for the current user.

## Events
- `GET /api/events` — Lists reconstructed events with heuristic confidence and evidence.
- `GET /api/events/{event_id}` — Event timeline, summary, evidence, and linked memories.
- `POST /api/events/reconstruct` — Runs weighted temporal/semantic/entity/geo clustering (`force_rebuild`, `link_threshold`). Preserves user-edited events unless `force_rebuild=true`.
- `PATCH /api/events/{event_id}` — Updates title, summary, dates, location, or associated `memory_ids`.
- `POST /api/events/{event_id}/merge` — Merges `source_event_ids` into `event_id`.
- `POST /api/events/{event_id}/split` — Splits selected `memory_ids` into a new event.

## Search & AI Assistant
- `POST /api/search` — Hybrid retrieval across MiniLM text vectors, CLIP visual vectors, keywords, entities, timestamps, metadata, and event context.
- `POST /api/assistant/ask` — RAG Q&A returning grounded `answer`, `sufficient_evidence`, `evidence_status`, `generation_mode` (`ollama` or `deterministic_grounded`), `confirmed_facts`, `inferences`, `citations`, and `related_events`.

## Demo Mode
- `POST /api/demo/seed` — Imports the synthetic files in `sample_data/` through the real ingestion, OCR, embedding, and event reconstruction pipeline.
