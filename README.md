# LifeCache

**AI-Powered Personal Memory & Event Reconstruction System**

LifeCache turns scattered personal digital content (photos, screenshots, PDFs, text notes, optional audio) into an organized, searchable memory system with event reconstruction and **evidence-grounded** natural-language Q&A. It reports only what the data shows: when there is no data for a date, it says so instead of guessing.

---

## How it works

```text
FIRST LAUNCH: user grants photo + media-location access
        |
AUTOMATIC GALLERY SCAN (newest first, incremental, duplicates skipped)
        |
EXTRACT (EXIF time and GPS, device time/GPS fallback, PDF/TXT text, OCR)
        |
EMBED (MiniLM-L6-v2 384-d text + OpenCLIP ViT-B-32 512-d image)
        |
RELATE (Temporal 25% + Semantic 35% + Entity 20% + Geo 20%)
        |
RECONSTRUCT EVENTS (DBSCAN + same-day anti-merge guard; an "event" needs >= 3 items over >= 10 min)
        |
ASK (date questions -> deterministic timeline from stored capture times;
     other questions -> hybrid retrieval + grounded RAG, optional Ollama with output check)
        |
EVIDENCE-BASED ANSWERS (citations; "No data found for <date>" when nothing exists)
```

### What the assistant will and will not do
- Date questions ("what was I doing on 8th and 10th November?") are answered from stored capture times only: time, item type, file name, GPS and text found in the item. No LLM is involved, so nothing can be invented.
- Each requested date is answered separately, including "No data found for ...".
- Photos with only 1-2 items are listed factually and are **not** turned into an event.
- Events need at least 3 items spread over at least 10 minutes. Titles use an event name only when 2+ items
  mention it; otherwise the title is the date and place. Summaries contain only facts from the items.
- "Load Sample Dataset" only adds/replaces sample items (tagged `is_sample`) and never deletes your own photos.
  Remove the sample data with `DELETE /api/demo/sample`.
- Items whose real capture date is unknown (only the upload time is known) are never placed on a calendar date.

### What it can read from the phone
| Source | Status |
|---|---|
| Photos and screenshots (with time + GPS) | Automatic after permission |
| Location | From photo GPS only. Android has no API for past location history |
| WhatsApp / other chats | Not readable by apps on Android. Use WhatsApp "Export chat" and import the file |
| PDFs, notes, audio | Import manually |

---

## Project structure

- `mobile/` Flutter Android app (Material 3, Riverpod, Dio, GoRouter)
- `backend/` FastAPI backend, intelligence pipeline, tests
- `sample_data/` Synthetic dataset for demos
- `docs/` [Architecture](docs/architecture.md), [API Documentation](docs/api_documentation.md), [Database Schema](docs/database_schema.md)

---

## Running the backend (Windows / CPU)

1. `Copy-Item backend\.env.example backend\.env`
   - **Local mode (default):** `USE_SUPABASE=false` uses SQLite (`backend/data/lifecache.db`) and private disk storage (`backend/uploads/`).
   - **Supabase mode:** run `backend/migrations/001_init.sql`, then set `USE_SUPABASE=true`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL`, `REQUIRE_AUTH=true`.
2. Install dependencies:
   ```powershell
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   backend\.venv\Scripts\python.exe -m pip install sentence-transformers rapidocr-onnxruntime onnxruntime
   ```
3. Start the server:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
   Swagger UI: `http://127.0.0.1:8000/docs`
4. Tests: `cd backend; .\.venv\Scripts\python.exe -m pytest -v`

## Running the Flutter app

1. `cd mobile; flutter pub get; flutter analyze; flutter test`
2. **Phone over USB** (USB debugging on):
   ```powershell
   adb reverse tcp:8000 tcp:8000
   flutter run -d <device-id>
   ```
   In the app, set Settings > Backend URL to `http://127.0.0.1:8000/api`.
   Re-run `adb reverse` whenever the cable is reconnected.
3. **Android emulator:** the default URL `http://10.0.2.2:8000/api` works.
4. On first launch the app asks for photo and media-location access, then scans your gallery automatically. **Load Sample Dataset** on Home still loads the synthetic demo data.

> Keep the project in an ASCII-only path (for example `C:\Dev\LifeCache`). Non-ASCII folder names break `gradlew.bat` on Windows.

## Privacy

- Local mode: everything stays on your machine (SQLite + `backend/uploads/`).
- The app only reads photos you grant access to, and uploads a downscaled copy (max 1600 px) plus capture time and GPS to **your** backend.
- Supabase mode stores data in your own Supabase project. Delete everything from Settings at any time.

## Place names and visual tags

- GPS coordinates are shown as place names ("Pune, Maharashtra"). For fully offline names run
  `pip install geonamescache` in the backend venv. Otherwise the backend asks OpenStreetMap
  (only coordinates rounded to ~1 km are sent). Turn that off with `LIFECACHE_GEOCODING_ONLINE=0`.
  Names are cached in `backend/data/geocode_cache.json`.
- Photo summaries include automatic visual tags (for example "food", "trees and greenery") computed
  from the stored CLIP image embeddings. They are guesses about what a picture shows and are always
  labelled as such.

## Optional local LLM (Ollama)

LifeCache works fully without an LLM. For natural phrasing of non-date answers:
```powershell
ollama pull qwen2.5:3b
ollama serve
```
LLM output is discarded if it cites missing evidence or adds years/times that are not in the evidence.

## Limitations

- Gallery photos only for automatic import (videos, SMS and chats are not read automatically).
- Event grouping is heuristic and may be imperfect. It is labelled as such in answers.
- Times are treated as local wall-clock time of the device that took the photo.
- Date questions list what exists; open-ended topical questions still use retrieval and may answer "not enough evidence".
