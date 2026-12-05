<<<<<<< HEAD
# LifeCache

**AI-Powered Personal Memory & Event Reconstruction System**

LifeCache converts scattered personal digital content—photos, screenshots, PDFs, text notes, and optional audio recordings—into an organized, searchable memory system with cross-modal event reconstruction and evidence-grounded natural-language Q&A.

---

## Core Workflow

```text
IMPORT PERSONAL MEMORIES (JPG, JPEG, PNG, WEBP, PDF, TXT, WAV, MP3, M4A)
        ↓
EXTRACT INFORMATION (EXIF Timestamp & GPS, PDF/TXT Text, RapidOCR / PaddleOCR)
        ↓
GENERATE AI EMBEDDINGS (MiniLM-L6-v2 384-d Text + OpenCLIP ViT-B-32 512-d Image)
        ↓
IDENTIFY RELATED MEMORIES (Temporal 25% + Semantic 35% + Entity 20% + Geo 20%)
        ↓
RECONSTRUCT EVENTS (DBSCAN Clustering + Same-Day Anti-Merge Guard + Evidence)
        ↓
ASK QUESTIONS (Hybrid Retrieval + Grounded RAG + Optional Ollama Qwen2.5 3B)
        ↓
GET EVIDENCE-BASED ANSWERS (With Inline Citations & Zero Hallucination)
```

---

## Project Structure

- `mobile/` — Flutter Android application (Material 3, Riverpod, Dio, GoRouter)
- `backend/` — Modular FastAPI Python backend, intelligence pipeline, and pytest suite
- `sample_data/` — Synthetic sample dataset for testing and hackathon demonstration
- `docs/` — [Architecture](file:///c:/ドキュメント/Bhavya/web%20dev/LifeCache/docs/architecture.md), [API Documentation](file:///c:/ドキュメント/Bhavya/web%20dev/LifeCache/docs/api_documentation.md), and [Database Schema](file:///c:/ドキュメント/Bhavya/web%20dev/LifeCache/docs/database_schema.md)

---

## Running the Backend (Windows / CPU)

1. Configure environment variables:
   ```powershell
   Copy-Item backend\.env.example backend\.env
   ```
   - **Local Dev Mode (default)**: `USE_SUPABASE=false` uses local SQLite (`backend/data/lifecache.db`) and private disk storage (`backend/uploads/`).
   - **Supabase Mode**: Run `backend/migrations/001_init.sql` in the Supabase SQL Editor, set `USE_SUPABASE=true`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL`, and `REQUIRE_AUTH=true`.

2. Install dependencies inside `backend\.venv`:
   ```powershell
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   backend\.venv\Scripts\python.exe -m pip install sentence-transformers rapidocr-onnxruntime onnxruntime
   ```

3. Start the FastAPI server:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
   Swagger UI: `http://127.0.0.1:8000/docs`

4. Run the automated test suite:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m pytest -v
   ```

---

## Running the Flutter Android App

1. Run static analysis & widget tests:
   ```powershell
   cd mobile
   flutter analyze
   flutter test
   ```

2. Connect an Android device over USB (with USB debugging enabled) and forward port `8000`:
   ```powershell
   adb reverse tcp:8000 tcp:8000
   flutter run
   ```
   - On an **Android Emulator**, use the default backend URL `http://10.0.2.2:8000/api`.
   - On a **USB physical phone** with `adb reverse`, open **Settings** in the app and set Backend URL to `http://127.0.0.1:8000/api` (or use your laptop's LAN IP, e.g. `http://192.168.x.x:8000/api`).
   - **Windows Unicode Path Note**: If your repository path contains non-ASCII characters (such as `c:\ドキュメント\...`), `gradlew.bat` may fail with `Could not find or load main class org.gradle.wrapper.GradleWrapperMain`. Create an ASCII drive/junction (e.g., `subst L: "c:\ドキュメント\Bhavya\web dev\LifeCache"` and run `flutter build apk` from `L:\mobile`).

3. In the app, tap **Load Sample Dataset** on the Home screen (or in Settings) to run the real ingestion, OCR, embedding, and event reconstruction pipeline on the synthetic files in `sample_data/`.

---

## Optional Local LLM (Ollama)

LifeCache works fully without an LLM using its deterministic evidence synthesizer. If you want natural-language phrasing via Ollama:
```powershell
ollama pull qwen2.5:3b
ollama serve
```

---

## Implementation Status

- [x] Phase 1: Project foundation
- [x] Phase 2: Database and memory ingestion
- [x] Phase 3: AI processing
- [x] Phase 4: Event reconstruction
- [x] Phase 5: AI assistant
- [x] Phase 6: Flutter UI
- [x] Phase 7: Integration, optimization, and documentation
=======
# LifeCache
>>>>>>> 785dcf52335a13f2efaeedc3bc55dbcd490523b6
