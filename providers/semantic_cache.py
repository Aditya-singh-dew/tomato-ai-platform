import asyncio
import math
import time
from typing import Any, Optional


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _local_text_embedding(text: str, dims: int = 128) -> list[float]:
    """
    Lightweight local embedding using hashed word + character trigrams.
    Works offline with zero API cost. Replace with OpenAI/Gemini embeddings
    in production (pgvector / Qdrant).
    """
    vec = [0.0] * dims
    cleaned = " ".join(text.lower().strip().split())
    if not cleaned:
        return vec

    tokens = cleaned.split()
    features = list(tokens)
    for i in range(len(cleaned) - 2):
        features.append(cleaned[i : i + 3])

    for feat in features:
        idx = hash(feat) % dims
        vec[idx] += 1.0

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    return vec


class SemanticCache:
    def __init__(self, similarity_threshold: float = 0.88, ttl_seconds: int = 300):
        self.similarity_threshold = similarity_threshold
        self.ttl_seconds = ttl_seconds
        self._lock = asyncio.Lock()
        # team_key -> list of entries
        self._store: dict[str, list[dict[str, Any]]] = {}
        self.hits = 0
        self.misses = 0

    def _build_cache_key_text(self, messages: list[dict[str, Any]]) -> str:
        # Include role + content so system prompt changes don't collide
        return "\n".join(
            f"{m.get('role', 'user')}:{m.get('content', '')}"
            for m in messages
            if m.get("content")
        )

    async def get(
        self,
        team_key: str,
        messages: list[dict[str, Any]],
        model: str,
    ) -> Optional[dict[str, Any]]:
        """
        Looks up a semantically similar cached response strictly within `team_key`.
        Returns the cached response dict with similarity score if hit, else None.
        """
        query_text = self._build_cache_key_text(messages)
        if not query_text:
            return None

        query_vec = _local_text_embedding(query_text)
        now = time.time()

        async with self._lock:
            entries = self._store.get(team_key, [])
            # Prune expired entries first
            active_entries = [e for e in entries if now - e["created_at"] < self.ttl_seconds]
            self._store[team_key] = active_entries

            best_score = -1.0
            best_entry = None

            for entry in active_entries:
                if entry["model_request"] != model:
                    continue
                score = _cosine_similarity(query_vec, entry["embedding"])
                if score > best_score:
                    best_score = score
                    best_entry = entry

            if best_entry and best_score >= self.similarity_threshold:
                self.hits += 1
                return {
                    "response": best_entry["response"],
                    "similarity": round(best_score, 4),
                }

            self.misses += 1
            return None

    async def set(
        self,
        team_key: str,
        messages: list[dict[str, Any]],
        model: str,
        response: dict[str, Any],
    ) -> None:
        query_text = self._build_cache_key_text(messages)
        if not query_text:
            return

        query_vec = _local_text_embedding(query_text)

        async with self._lock:
            entries = self._store.setdefault(team_key, [])
            entries.append(
                {
                    "embedding": query_vec,
                    "model_request": model,
                    "response": response,
                    "created_at": time.time(),
                }
            )

    async def get_stats(self) -> dict[str, Any]:
        async with self._lock:
            total = self.hits + self.misses
            hit_rate = round((self.hits / total) * 100, 2) if total > 0 else 0.0
            total_entries = sum(len(v) for v in self._store.values())
            return {
                "hits": self.hits,
                "misses": self.misses,
                "hit_rate_percent": hit_rate,
                "cached_entries": total_entries,
                "similarity_threshold": self.similarity_threshold,
                "ttl_seconds": self.ttl_seconds,
            }


semantic_cache = SemanticCache(similarity_threshold=0.88, ttl_seconds=300)