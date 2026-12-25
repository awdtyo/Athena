"""Small float32 vector helpers used for local semantic recall.

Vectors are stored as packed little-endian float32 BLOBs. Pure-Python
fallbacks keep the feature usable even when numpy/model2vec are absent.
"""

from __future__ import annotations

import hashlib
import heapq
import math
import sys
from array import array
from typing import Any, Iterable, Sequence


def pack_vector(values: Iterable[float]) -> bytes:
    packed = array("f", (float(value) for value in values))
    if sys.byteorder != "little":
        packed.byteswap()
    return packed.tobytes()


def unpack_vector(blob: bytes | memoryview | None, dim: int | None = None) -> list[float]:
    if not blob:
        return []
    packed = array("f")
    packed.frombytes(bytes(blob))
    if sys.byteorder != "little":
        packed.byteswap()
    values = list(packed)
    if dim is not None and dim >= 0 and len(values) > dim:
        return values[:dim]
    return values


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def normalize_vector(values: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(value) * float(value) for value in values))
    if norm <= 1e-12:
        return [0.0 for _ in values]
    return [float(value) / norm for value in values]


def fit_dimension(values: Sequence[float], dim: int) -> list[float]:
    """Optionally truncate/pad to a configured dimension and re-normalize."""
    if dim <= 0 or len(values) == dim:
        return list(values)
    if len(values) > dim:
        fitted = list(values[:dim])
    else:
        fitted = list(values) + [0.0] * (dim - len(values))
    return normalize_vector(fitted)


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        left_norm += fa * fa
        right_norm += fb * fb
    if left_norm <= 1e-12 or right_norm <= 1e-12:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)


def _numpy_top_k(
    rows: list[tuple[str, list[float]]],
    query: Sequence[float],
    limit: int,
) -> list[tuple[str, float]] | None:
    try:
        import numpy as np  # type: ignore[import-not-found]
    except Exception:
        return None
    if not rows:
        return []
    matrix = np.asarray([row[1] for row in rows], dtype=np.float32)
    vector = np.asarray(list(query), dtype=np.float32)
    if matrix.shape[1] != vector.shape[0]:
        return None
    norms = np.linalg.norm(matrix, axis=1)
    query_norm = float(np.linalg.norm(vector))
    if query_norm <= 1e-12:
        return []
    denom = norms * query_norm
    denom[denom <= 1e-12] = 1.0
    scores = (matrix @ vector) / denom
    indices = np.argsort(-scores)[:limit]
    return [
        (rows[int(index)][0], float(scores[int(index)]))
        for index in indices
        if float(scores[int(index)]) > 0.0
    ]


def top_k_similarity(
    rows: list[tuple[str, list[float]]],
    query: Sequence[float],
    *,
    limit: int,
    min_score: float = 0.0,
) -> list[tuple[str, float]]:
    """Return (id, cosine) pairs for the closest vectors, best first."""
    if not rows or not query or limit <= 0:
        return []
    accelerated = _numpy_top_k(rows, query, limit)
    if accelerated is not None:
        return [item for item in accelerated if item[1] >= min_score]
    scored: list[tuple[float, str]] = []
    for row_id, vector in rows:
        if len(vector) != len(query):
            continue
        score = cosine_similarity(vector, query)
        if score > 0.0 and score >= min_score:
            scored.append((score, row_id))
    best = heapq.nlargest(limit, scored, key=lambda item: item[0])
    return [(row_id, score) for score, row_id in best]


def vector_stats(value: Any) -> tuple[int, str]:
    return len(value) if isinstance(value, (list, tuple)) else 0, type(value).__name__
