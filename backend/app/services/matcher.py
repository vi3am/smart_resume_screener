import logging
import threading

from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

logger = logging.getLogger(__name__)

MODEL_NAME = "all-MiniLM-L6-v2"

_model = None
_model_lock = threading.Lock()


class ModelInferenceError(RuntimeError):
    """Raised when the embedding model fails to load or run inference."""


class ModelLoadError(ModelInferenceError):
    """Raised when the embedding model cannot be initialized."""


def _load_sentence_transformer() -> SentenceTransformer:
    try:
        return SentenceTransformer(MODEL_NAME, local_files_only=True)
    except Exception:
        return SentenceTransformer(MODEL_NAME)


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
        return model.encode(
            texts,
            normalize_embeddings=normalize_embeddings,
            show_progress_bar=False,
        )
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
        embeddings = model.encode([job_description, resume_text])
        similarity = cosine_similarity([embeddings[0]], [embeddings[1]])[0][0]
    except ModelInferenceError:
        raise
    except Exception as exc:
        logger.exception("Legacy semantic scoring inference failed")
        raise ModelInferenceError("Embedding inference failed.") from exc
    return round(min(100.0, max(0.0, float(similarity) * 100)), 2)
