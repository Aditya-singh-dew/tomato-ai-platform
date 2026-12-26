import asyncio
import math
import time
from typing import Any, Optional


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_values[int(k)], 2)
    return round(sorted_values[f] * (c - k) + sorted_values[c] * (k - f), 2)


class AsyncTracePipeline:
    def __init__(self, max_queue_size: int = 10000):
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=max_queue_size
        )
        self._worker_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        self._traces: list[dict[str, Any]] = []

    def start_worker(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._consume())

    async def stop_worker(self) -> None:
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    def emit(self, trace: dict[str, Any]) -> None:
        """
        Non-blocking fire-and-forget enqueue on the hot path.
        Never awaits database writes.
        """
        trace.setdefault("timestamp", time.time())
        try:
            self._queue.put_nowait(trace)
        except asyncio.QueueFull:
            # Drop trace rather than blocking customer requests
            print("[TRACE WARNING] Queue full; dropping trace.")

    async def _consume(self) -> None:
        while True:
            trace = await self._queue.get()
            try:
                async with self._lock:
                    self._traces.append(trace)
            finally:
                self._queue.task_done()

    async def get_dashboard(self) -> dict[str, Any]:
        async with self._lock:
            traces = list(self._traces)

        total = len(traces)
        if total == 0:
            return {
                "total_requests": 0,
                "error_rate_percent": 0.0,
                "cache_hit_rate_percent": 0.0,
                "p50_latency_ms": 0.0,
                "p95_latency_ms": 0.0,
                "total_spend_inr": 0.0,
                "spend_by_team": {},
                "recent_traces": [],
            }

        latencies = sorted(t.get("latency_ms", 0.0) for t in traces)
        errors = sum(1 for t in traces if t.get("status") == "error")
        cache_hits = sum(1 for t in traces if t.get("cache_hit"))
        total_spend = 0.0
        spend_by_team: dict[str, float] = {}

        for t in traces:
            cost = float(t.get("cost_inr", 0.0))
            total_spend += cost
            team = t.get("team", "default-team")
            spend_by_team[team] = round(spend_by_team.get(team, 0.0) + cost, 6)

        return {
            "total_requests": total,
            "error_rate_percent": round((errors / total) * 100, 2),
            "cache_hit_rate_percent": round((cache_hits / total) * 100, 2),
            "p50_latency_ms": _percentile(latencies, 50),
            "p95_latency_ms": _percentile(latencies, 95),
            "total_spend_inr": round(total_spend, 6),
            "spend_by_team": spend_by_team,
            "recent_traces": traces[-20:][::-1],
        }


trace_pipeline = AsyncTracePipeline()