# LifeCache Database Schema

LifeCache uses a unified SQLAlchemy schema that runs identically against **Supabase PostgreSQL + pgvector** (`USE_SUPABASE=true`) and **local SQLite** (`USE_SUPABASE=false`) via the `VectorType` SQLAlchemy `TypeDecorator`.

See [001_init.sql](file:///c:/ドキュメント/Bhavya/web%20dev/LifeCache/backend/migrations/001_init.sql) for the full DDL, HNSW vector indexes, and Row Level Security policies.

## Tables

### `memories`
Stores every imported digital memory alongside extracted text, metadata, and separate text/image embeddings.

| Column | Type | Notes |
|---|---|---|
| `id` | `VARCHAR(36)` | UUID primary key |
| `user_id` | `VARCHAR(128)` | Owner user ID (enforced by RLS on Supabase) |
| `source_type` | `VARCHAR(32)` | `photo`, `screenshot`, `document`, `note`, `audio` |
| `file_name` | `VARCHAR(255)` | Sanitized original filename |
| `file_path` | `VARCHAR(512)` | Private storage path / bucket object key |
| `mime_type` | `VARCHAR(128)` | Validated MIME type |
| `file_size_bytes` | `INTEGER` | File size in bytes |
| `content` | `TEXT` | Raw note or text content |
| `extracted_text` | `TEXT` | PDF/TXT extracted text, OCR output, or audio transcript |
| `image_description` | `TEXT` | Factual EXIF/OCR summary (never fabricated) |
| `captured_at` | `TIMESTAMPTZ` | EXIF / document creation timestamp or upload fallback |
| `latitude` | `DOUBLE PRECISION` | EXIF GPS latitude |
| `longitude` | `DOUBLE PRECISION` | EXIF GPS longitude |
| `text_embedding` | `VECTOR(384)` | `all-MiniLM-L6-v2` semantic embedding |
| `image_embedding` | `VECTOR(512)` | `CLIP ViT-B-32` visual embedding |
| `metadata` | `JSONB` | EXIF, extracted entities, keywords, file hash, dimensions |
| `processing_status` | `VARCHAR(32)` | `pending`, `processing`, `completed`, `failed` |
| `processing_error` | `TEXT` | Failure reason for retry diagnostics |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | Audit timestamps |

### `events`
Stores reconstructed personal events grouped from related memories.

- `id`, `user_id`, `title`, `summary`, `start_time`, `end_time`, `location`
- `confidence` (`0.0`–`1.0` heuristic score) and `confidence_label` (`high`, `medium`, `low`)
- `evidence` (`JSONB` list of signal explanations)
- `is_user_edited` (`BOOLEAN`)

### `event_memories`
Many-to-many link between `events` and `memories` with `relevance_score` and cascading deletes.
