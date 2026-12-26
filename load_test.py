import asyncio
import math
import os
import time
from typing import Any

import httpx

GATEWAY_URL = os.getenv(
    "TOMATO_GATEWAY_URL",
    "http://127.0.0.1:8000/v1/chat/completions",
)
API_KEY = os.getenv("TOMATO_API_KEY", "")
CONCURRENCY = int(os.getenv("CONCURRENCY", "50"))


def percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    k = (len(sorted_values) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_values[int(k)], 2)
    return round(sorted_values[f] * (c - k) + sorted_values[c] * (k - f), 2)


async def send_streaming_request(
    client: httpx.AsyncClient,
    request_num: int,
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {API_KEY}",
    }
    payload = {
        "model": "auto",
        "stream": True,
        "messages": [
            {
                "role": "user",
                "content": f"Load test #{request_num}: Reply with one short sentence.",
            }
        ],
    }

    start = time.perf_counter()
    first_chunk_time = None
    chunks = 0

    try:
        async with client.stream(
            "POST",
            GATEWAY_URL,
            headers=headers,
            json=payload,
            timeout=60.0,
        ) as response:
            status = response.status_code

            if status != 200:
                body = await response.aread()
                return {
                    "ok": False,
                    "status": status,
                    "ttfb_ms": (time.perf_counter() - start) * 1000,
                    "total_ms": (time.perf_counter() - start) * 1000,
                    "chunks": 0,
                    "error": body.decode(errors="ignore")[:120],
                }

            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    if first_chunk_time is None:
                        first_chunk_time = time.perf_counter()
                    chunks += 1
                    if line.strip() == "data: [DONE]":
                        break

            end = time.perf_counter()
            return {
                "ok": True,
                "status": status,
                "ttfb_ms": ((first_chunk_time or end) - start) * 1000,
                "total_ms": (end - start) * 1000,
                "chunks": chunks,
                "error": None,
            }

    except Exception as exc:
        end = time.perf_counter()
        return {
            "ok": False,
            "status": 0,
            "ttfb_ms": (end - start) * 1000,
            "total_ms": (end - start) * 1000,
            "chunks": chunks,
            "error": f"{type(exc).__name__}: {exc}",
        }


async def run_load_test() -> None:
    if not API_KEY:
        raise SystemExit(
            "Error: set TOMATO_API_KEY first, e.g.:\n"
            "  export TOMATO_API_KEY='your_gateway_api_key'"
        )

    print(f"Sending {CONCURRENCY} concurrent streaming requests to {GATEWAY_URL} ...")
    limits = httpx.Limits(
        max_connections=CONCURRENCY,
        max_keepalive_connections=CONCURRENCY,
    )

    wall_start = time.perf_counter()
    async with httpx.AsyncClient(limits=limits) as client:
        tasks = [send_streaming_request(client, i + 1) for i in range(CONCURRENCY)]
        results = await asyncio.gather(*tasks)
    wall_duration_s = time.perf_counter() - wall_start

    ok_results = [r for r in results if r["ok"]]
    err_results = [r for r in results if not r["ok"]]

    ttfb_ms = sorted(r["ttfb_ms"] for r in ok_results)
    total_ms = sorted(r["total_ms"] for r in ok_results)

    print("\n=== Tomato AI Gateway — 50-Stream Load Test Report ===")
    print(f"Total requests:   {len(results)}")
    print(f"Succeeded (200):  {len(ok_results)}")
    print(f"Failed:           {len(err_results)}")
    print(f"Wall time:        {wall_duration_s:.2f} s")
    print(f"Throughput:       {len(results) / wall_duration_s:.2f} req/s")

    if ok_results:
        print("\n--- Latency Percentiles (ms) ---")
        print(
            f"TTFB (first chunk): p50={percentile(ttfb_ms, 50)} ms | "
            f"p95={percentile(ttfb_ms, 95)} ms | "
            f"p99={percentile(ttfb_ms, 99)} ms"
        )
        print(
            f"Total stream time:  p50={percentile(total_ms, 50)} ms | "
            f"p95={percentile(total_ms, 95)} ms | "
            f"p99={percentile(total_ms, 99)} ms"
        )

    if err_results:
        print("\n--- Sample Errors ---")
        for err in err_results[:5]:
            print(f"HTTP {err['status']}: {err['error']}")


if __name__ == "__main__":
    asyncio.run(run_load_test())