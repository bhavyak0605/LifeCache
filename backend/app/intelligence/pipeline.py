"""Unified Memory Intelligence Pipeline: OCR, optional STT, entity extraction, and embeddings."""

from pathlib import Path
import logging
import tempfile

from app.config import get_settings
from app.intelligence.embeddings import EmbeddingManager, get_embedding_manager
from app.intelligence.entity_extractor import extract_entities_and_keywords
from app.intelligence.ocr_engine import OCREngine, get_ocr_engine
from app.models.memory import Memory

logger = logging.getLogger("lifecache.pipeline")


class MemoryIntelligencePipeline:
    """Processes a Memory record to extract OCR/transcript, entities, and embeddings."""

    def __init__(
        self,
        ocr_engine: OCREngine | None = None,
        embedding_manager: EmbeddingManager | None = None,
    ):
        self.settings = get_settings()
        self.ocr_engine = ocr_engine or get_ocr_engine()
        self.embeddings = embedding_manager or get_embedding_manager()
        self._whisper_model = None

    def _transcribe_audio(self, raw_bytes: bytes, file_name: str) -> str | None:
        """Optional CPU INT8 speech-to-text using faster-whisper."""
        if not self.settings.ENABLE_SPEECH_TO_TEXT:
            return None
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            logger.info("faster-whisper not installed; skipping audio transcription.")
            return None

        if self._whisper_model is None:
            self._whisper_model = WhisperModel(
                self.settings.WHISPER_MODEL_SIZE,
                device="cpu",
                compute_type="int8",
            )

        suffix = Path(file_name).suffix or ".wav"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            tmp.write(raw_bytes)
            tmp.flush()
            segments, _ = self._whisper_model.transcribe(tmp.name, beam_size=1)
            transcript = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
            return transcript.strip() or None

    def _build_factual_image_summary(self, memory: Memory, ocr_text: str | None) -> str:
        """Construct a strictly factual summary from observed metadata and OCR (never fabricated)."""
        meta = memory.metadata_json or {}
        parts: list[str] = []

        label = "Screenshot" if memory.source_type == "screenshot" else "Photograph"
        dims = (
            f"{meta['width']}x{meta['height']}"
            if meta.get("width") and meta.get("height")
            else None
        )
        if dims:
            parts.append(f"{label} ({dims})")
        else:
            parts.append(label)

        if meta.get("camera_make") or meta.get("camera_model"):
            cam = " ".join(str(x) for x in [meta.get("camera_make"), meta.get("camera_model")] if x)
            parts.append(f"captured on {cam}")

        if memory.latitude is not None and memory.longitude is not None:
            parts.append(f"with GPS ({memory.latitude:.4f}, {memory.longitude:.4f})")

        if ocr_text:
            snippet = " ".join(ocr_text.split())[:180]
            parts.append(f"containing visible text: \"{snippet}\"")

        return " ".join(parts) + "."

    def process_memory(self, memory: Memory, raw_bytes: bytes) -> Memory:
        """Run OCR/audio transcription, entity extraction, and text/image embeddings."""
        meta = dict(memory.metadata_json or {})

        # 1. Visual processing for photos and screenshots
        if memory.source_type in {"photo", "screenshot"}:
            ocr_text = self.ocr_engine.extract_text(raw_bytes)
            if ocr_text:
                memory.extracted_text = ocr_text
                meta["ocr_backend"] = self.ocr_engine.active_backend
            memory.image_description = self._build_factual_image_summary(memory, ocr_text)
            memory.image_embedding = self.embeddings.encode_image(raw_bytes)

        # 2. Optional audio transcription
        elif memory.source_type == "audio":
            transcript = self._transcribe_audio(raw_bytes, memory.file_name)
            if transcript:
                memory.extracted_text = transcript
                meta["stt_model"] = f"faster-whisper-{self.settings.WHISPER_MODEL_SIZE}"

        # 3. Combine available grounded textual sources for entity extraction & text embedding
        text_parts: list[str] = []
        if memory.content:
            text_parts.append(memory.content)
        if memory.extracted_text:
            text_parts.append(memory.extracted_text)
        # Include filename stem only as weak contextual hint when no text exists
        if not text_parts:
            stem = Path(memory.file_name).stem.replace("_", " ").replace("-", " ")
            if stem:
                text_parts.append(stem)

        combined_text = "\n".join(text_parts).strip()

        # 4. Entity & keyword extraction
        entities = extract_entities_and_keywords(combined_text)
        meta["entities"] = entities.to_dict()
        memory.metadata_json = meta

        # 5. Text embedding (384-d)
        if combined_text:
            memory.text_embedding = self.embeddings.encode_text(combined_text)

        return memory


_pipeline_singleton: MemoryIntelligencePipeline | None = None


def get_memory_intelligence_pipeline() -> MemoryIntelligencePipeline:
    global _pipeline_singleton
    if _pipeline_singleton is None:
        _pipeline_singleton = MemoryIntelligencePipeline()
    return _pipeline_singleton
