import os
from pathlib import Path
from threading import Lock

import numpy as np
from model2vec_rs import StaticModel

_cached_model: StaticModel | None = None
_model_lock = Lock()


def _model() -> StaticModel:
    global _cached_model  # noqa: PLW0603
    with _model_lock:
        if _cached_model is None:
            # Small per-transcription batches are faster without tokenizer thread scheduling.
            os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
            path = (Path(__file__).resolve().parents[1] / "models" / "blink-8M").resolve(strict=True)
            _cached_model = StaticModel.from_pretrained(path, normalize=True)
        return _cached_model


def embed_query(search: str) -> np.ndarray:
    return _model().encode(search)


def related_keywords(query: np.ndarray, keywords: list[str]) -> list[tuple[str, float]]:
    if not keywords:
        return []
    similarities = _model().encode(keywords) @ query
    return sorted(
        (
            (keyword, float(score))
            for keyword, score in zip(keywords, similarities, strict=True)
            if score > np.float32(0.60)
        ),
        key=lambda match: match[1],
        reverse=True,
    )
