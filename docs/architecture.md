# LifeCache System Architecture

## 1. Architectural Style
LifeCache uses a **modular monolithic** architecture with strict separation between:
- **Flutter Mobile Client (`mobile/`)**: Material 3 UI, Riverpod state management, GoRouter navigation, Dio HTTP client.
- **FastAPI Backend (`backend/app/`)**: REST API routers, Pydantic validation schemas, database ORM & vector layer, ingestion services, AI intelligence pipeline, event reconstruction engine, and RAG assistant.
- **Storage & Database**:
  - **Production / Cloud Mode (`USE_SUPABASE=true`)**: Supabase PostgreSQL + `pgvector` + Supabase Storage (private bucket) + Supabase Auth (JWT + Row Level Security).
  - **Local / Offline Dev Mode (`USE_SUPABASE=false`)**: Local SQLite database (`backend/data/lifecache.db`) + local private file storage (`backend/uploads/`) + in-process cosine similarity vector search.

## 2. End-to-End Processing Flow

```text
User Imports Content (Photo / Screenshot / PDF / TXT / Audio)
        ↓
Flutter Mobile App (Image Picker / File Picker -> Multipart Upload)
        ↓
FastAPI Upload Endpoint (Type/Size/Filename Validation)
        ↓
Media Ingestion Pipeline (Metadata, EXIF timestamp & GPS, PDF/TXT text)
        ↓
AI Processing Pipeline (OCR + Entity/Keyword Extraction + MiniLM-L6-v2 384d + CLIP ViT-B-32 512d)
        ↓
Memory Database (memories table: structured metadata + separate text & image vectors)
        ↓
Event Reconstruction Engine (Weighted Temporal/Semantic/Entity/Geo Scoring + Clustering + Evidence)
        ↓
Hybrid Retrieval Engine (Vector + Keyword + Time + Metadata + Event Graph)
        ↓
Grounded RAG Assistant (Evidence Citations + Anti-Hallucination Rules + Optional Ollama Qwen2.5 3B)
```

## 3. Hardware & Privacy Design
- **CPU-First AI**: Models are lazily loaded once as singletons and cached in memory (`all-MiniLM-L6-v2`, `CLIP ViT-B-32`, OCR). No GPU is required.
- **LLM Resilience**: If Ollama (`qwen2.5:3b`) is unavailable, the assistant uses a deterministic evidence-grounded synthesizer so Q&A remains functional and strictly factual.
- **Privacy Controls**: Private storage only, strict file type/size validation, path traversal sanitization, user-scoped queries, and full deletion of both DB records and stored media files.
