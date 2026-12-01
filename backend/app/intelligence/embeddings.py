"""Lazy-loaded CPU embedding models: MiniLM-L6-v2 (384-d text) and CLIP ViT-B-32 (512-d image/text)."""

from io import BytesIO
import logging
import math
import re
from typing import Sequence

from PIL import Image

from app.config import get_settings

logger = logging.getLogger("lifecache.embeddings")


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [round(v / norm, 6) for v in vec]


def _deterministic_test_embedding(text: str, dim: int) -> list[float]:
    """Deterministic unit-norm bag-of-n-grams projection ONLY used when ENABLE_AI_MODELS=false in fast tests."""
    import hashlib

    vec = [0.0] * dim
    tokens = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] % 2 == 0) else -1.0
        vec[idx] += sign
    return _l2_normalize(vec)


class EmbeddingManager:
    """Singleton manager that loads MiniLM-L6-v2 and CLIP ViT-B-32 once on CPU."""

    def __init__(self):
        self._text_backend: str | None = None
        self._st_model = None
        self._hf_tokenizer = None
        self._hf_model = None

        self._clip_model = None
        self._clip_preprocess = None
        self._clip_tokenizer = None

    def _ensure_text_model(self) -> None:
        if self._text_backend is not None:
            return
        settings = get_settings()
        if not settings.ENABLE_AI_MODELS:
            self._text_backend = "disabled"
            return

        model_name = settings.TEXT_EMBEDDING_MODEL
        try:
            from sentence_transformers import SentenceTransformer

            self._st_model = SentenceTransformer(model_name, device="cpu")
            self._text_backend = "sentence_transformers"
            logger.info("Loaded SentenceTransformer model: %s", model_name)
            return
        except ImportError:
            logger.info("sentence-transformers not installed; trying transformers AutoModel for %s", model_name)
        except Exception as exc:
            logger.warning("SentenceTransformer failed (%s); trying transformers AutoModel", exc)

        import torch  # noqa: F401
        from transformers import AutoModel, AutoTokenizer

        self._hf_tokenizer = AutoTokenizer.from_pretrained(model_name)
        self._hf_model = AutoModel.from_pretrained(model_name)
        self._hf_model.eval()
        self._text_backend = "transformers"
        logger.info("Loaded HuggingFace transformers model on CPU: %s", model_name)

    def _ensure_clip_model(self) -> None:
        if self._clip_model is not None:
            return
        settings = get_settings()
        if not settings.ENABLE_AI_MODELS:
            return

        import open_clip

        model, _, preprocess = open_clip.create_model_and_transforms(
            settings.IMAGE_EMBEDDING_MODEL,
            pretrained=settings.IMAGE_EMBEDDING_PRETRAINED,
            device="cpu",
        )
        model.eval()
        self._clip_model = model
        self._clip_preprocess = preprocess
        self._clip_tokenizer = open_clip.get_tokenizer(settings.IMAGE_EMBEDDING_MODEL)
        logger.info(
            "Loaded OpenCLIP model %s (%s) on CPU",
            settings.IMAGE_EMBEDDING_MODEL,
            settings.IMAGE_EMBEDDING_PRETRAINED,
        )

    def encode_text(self, text: str | None) -> list[float] | None:
        """Encode text into a 384-dimensional normalized vector."""
        if not text or not text.strip():
            return None
        cleaned = text.strip()
        self._ensure_text_model()

        if self._text_backend == "disabled":
            return _deterministic_test_embedding(cleaned, 384)

        if self._text_backend == "sentence_transformers" and self._st_model is not None:
            vec = self._st_model.encode(cleaned, normalize_embeddings=True)
            return [float(x) for x in vec.tolist()]

        if self._text_backend == "transformers" and self._hf_model is not None:
            import torch
            import torch.nn.functional as F

            encoded = self._hf_tokenizer(
                cleaned,
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors="pt",
            )
            with torch.no_grad():
                outputs = self._hf_model(**encoded)
                token_embeddings = outputs.last_hidden_state
                mask = encoded["attention_mask"].unsqueeze(-1).expand(token_embeddings.size()).float()
                summed = torch.sum(token_embeddings * mask, dim=1)
                counts = torch.clamp(mask.sum(dim=1), min=1e-9)
                pooled = F.normalize(summed / counts, p=2, dim=1)
            return [float(x) for x in pooled[0].tolist()]

        return None

    def encode_image(self, image_bytes: bytes) -> list[float] | None:
        """Encode image bytes into a 512-dimensional CLIP vector."""
        settings = get_settings()
        if not settings.ENABLE_AI_MODELS:
            return _deterministic_test_embedding(str(len(image_bytes)), 512)

        self._ensure_clip_model()
        if self._clip_model is None or self._clip_preprocess is None:
            return None

        import torch
        import torch.nn.functional as F

        with Image.open(BytesIO(image_bytes)) as img:
            tensor = self._clip_preprocess(img.convert("RGB")).unsqueeze(0)

        with torch.no_grad():
            features = self._clip_model.encode_image(tensor)
            features = F.normalize(features, p=2, dim=-1)
        return [float(x) for x in features[0].tolist()]

    def encode_clip_text(self, query: str | None) -> list[float] | None:
        """Encode a text query into the 512-d CLIP space for image-text visual retrieval."""
        if not query or not query.strip():
            return None
        settings = get_settings()
        if not settings.ENABLE_AI_MODELS:
            return _deterministic_test_embedding(query, 512)

        self._ensure_clip_model()
        if self._clip_model is None or self._clip_tokenizer is None:
            return None

        import torch
        import torch.nn.functional as F

        tokens = self._clip_tokenizer([query.strip()])
        with torch.no_grad():
            features = self._clip_model.encode_text(tokens)
            features = F.normalize(features, p=2, dim=-1)
        return [float(x) for x in features[0].tolist()]

    def warm_up(self) -> dict[str, str]:
        """Optional warm-up helper to inspect loaded model backends."""
        self._ensure_text_model()
        self._ensure_clip_model()
        return {
            "text_backend": self._text_backend or "uninitialized",
            "clip_loaded": "yes" if self._clip_model is not None else "no",
        }


_embedding_manager: EmbeddingManager | None = None


def get_embedding_manager() -> EmbeddingManager:
    global _embedding_manager
    if _embedding_manager is None:
        _embedding_manager = EmbeddingManager()
    return _embedding_manager
