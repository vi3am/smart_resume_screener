import logging
import re
import threading

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

from app.config import settings

logger = logging.getLogger(__name__)

MODEL_NAME = "all-MiniLM-L6-v2"
VALID_EMBEDDING_DEVICE_RE = re.compile(r"^(cpu|cuda|mps|auto|cuda:\d+)$")

_model = None
_model_lock = threading.Lock()
_inference_lock = threading.Lock()


class ModelInferenceError(RuntimeError):
    """Raised when the embedding model fails to load or run inference."""


class ModelLoadError(ModelInferenceError):
    """Raised when the embedding model cannot be initialized."""


def resolve_embedding_device(device: str | None = None) -> str | None:
    raw = settings.EMBEDDING_DEVICE if device is None else device
    if not isinstance(raw, str):
        raise ValueError("EMBEDDING_DEVICE must be a string")
    normalized = raw.strip().lower()
    if not VALID_EMBEDDING_DEVICE_RE.match(normalized):
        raise ValueError(
            f"Invalid EMBEDDING_DEVICE {raw!r}. Use 'cpu', 'cuda', 'cuda:<index>', 'mps', or 'auto'."
        )
    return None if normalized == "auto" else normalized


def _load_sentence_transformer() -> SentenceTransformer:
    device = resolve_embedding_device()
    device_kwargs = {"device": device} if device is not None else {}
    try:
        return SentenceTransformer(MODEL_NAME, local_files_only=True, **device_kwargs)
    except Exception:
        return SentenceTransformer(MODEL_NAME, **device_kwargs)


def get_model():
    global _model
    model = _model
    if model is not None:
        return model
    with _model_lock:
        if _model is None:
            try:
                _model = _load_sentence_transformer()
            except Exception as exc:
                logger.exception("Failed to load embedding model %s", MODEL_NAME)
                raise ModelLoadError("Embedding model could not be loaded.") from exc
        return _model


def encode_texts(texts: list[str], *, normalize_embeddings: bool = True):
    model = get_model()
    try:
        with _inference_lock:
            embeddings = model.encode(
                texts,
                normalize_embeddings=normalize_embeddings,
                show_progress_bar=False,
            )
        arr = np.asarray(embeddings, dtype=float)
        if arr.size > 0 and not np.all(np.isfinite(arr)):
            raise ModelInferenceError("Embedding inference returned non-finite values.")
        return embeddings
    except ModelInferenceError:
        raise
    except Exception as exc:
        logger.exception("Embedding inference failed for chunk_count=%s", len(texts))
        raise ModelInferenceError("Embedding inference failed.") from exc


def score_resume(job_description: str, resume_text: str) -> float:
    if not resume_text or not resume_text.strip():
        return 0.0
    model = get_model()
    try:
        with _inference_lock:
            embeddings = model.encode([job_description, resume_text])
        arr = np.asarray(embeddings, dtype=float)
        if arr.size > 0 and not np.all(np.isfinite(arr)):
            raise ModelInferenceError("Embedding inference returned non-finite values.")
        similarity = cosine_similarity([embeddings[0]], [embeddings[1]])[0][0]
    except ModelInferenceError:
        raise
    except Exception as exc:
        logger.exception("Legacy semantic scoring inference failed")
        raise ModelInferenceError("Embedding inference failed.") from exc
    return round(min(100.0, max(0.0, float(similarity) * 100)), 2)


def score_resumes_batch(job_description: str, resume_texts: list[str]) -> list[float]:
    if not resume_texts:
        return []
    non_empty_indices = [i for i, text in enumerate(resume_texts) if text and text.strip()]
    scores = [0.0] * len(resume_texts)
    if not non_empty_indices:
        return scores

    texts_to_encode = [job_description] + [resume_texts[i] for i in non_empty_indices]
    vecs = encode_texts(texts_to_encode, normalize_embeddings=True)
    similarities = cosine_similarity([vecs[0]], vecs[1:])[0]
    for idx, sim in zip(non_empty_indices, similarities, strict=True):
        scores[idx] = round(min(100.0, max(0.0, float(sim) * 100)), 2)
    return scores
