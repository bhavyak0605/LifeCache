"""Modular CPU-friendly OCR wrapper (PaddleOCR with RapidOCR ONNX fallback)."""

from io import BytesIO
import logging
import numpy as np
from PIL import Image

from app.config import get_settings

logger = logging.getLogger("lifecache.ocr")


class OCREngine:
    """Lazy-loaded singleton OCR wrapper for screenshots and images."""

    def __init__(self):
        self._engine_type: str | None = None
        self._engine = None
        self._initialized = False

    def _init_engine(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        settings = get_settings()
        pref = (settings.OCR_ENGINE or "auto").lower()

        if pref in {"auto", "paddleocr"}:
            try:
                from paddleocr import PaddleOCR

                self._engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
                self._engine_type = "paddleocr"
                logger.info("Initialized PaddleOCR engine")
                return
            except Exception as exc:
                logger.info("PaddleOCR unavailable (%s); checking RapidOCR fallback", exc)

        if pref in {"auto", "rapidocr"}:
            try:
                from rapidocr_onnxruntime import RapidOCR

                self._engine = RapidOCR()
                self._engine_type = "rapidocr"
                logger.info("Initialized RapidOCR ONNX engine")
                return
            except Exception as exc:
                logger.warning("RapidOCR unavailable (%s); OCR disabled", exc)

        self._engine_type = "none"

    @property
    def active_backend(self) -> str:
        self._init_engine()
        return self._engine_type or "none"

    def extract_text(self, image_bytes: bytes) -> str | None:
        """Run OCR on raw image bytes and return extracted text lines."""
        self._init_engine()
        if self._engine is None:
            return None

        try:
            with Image.open(BytesIO(image_bytes)) as img:
                rgb = img.convert("RGB")
                arr = np.array(rgb)
        except Exception as exc:
            logger.warning("Could not decode image for OCR: %s", exc)
            return None

        lines: list[str] = []
        try:
            if self._engine_type == "paddleocr":
                result = self._engine.ocr(arr, cls=True)
                if result:
                    for page in result:
                        if not page:
                            continue
                        for item in page:
                            if len(item) >= 2 and item[1]:
                                txt = str(item[1][0]).strip()
                                if txt:
                                    lines.append(txt)
            elif self._engine_type == "rapidocr":
                result, _ = self._engine(arr)
                if result:
                    for item in result:
                        if len(item) >= 2 and item[1]:
                            txt = str(item[1]).strip()
                            if txt:
                                lines.append(txt)
        except Exception as exc:
            logger.warning("OCR inference failed: %s", exc)
            return None

        text = "\n".join(lines).strip()
        return text or None


_ocr_singleton: OCREngine | None = None


def get_ocr_engine() -> OCREngine:
    global _ocr_singleton
    if _ocr_singleton is None:
        _ocr_singleton = OCREngine()
    return _ocr_singleton
