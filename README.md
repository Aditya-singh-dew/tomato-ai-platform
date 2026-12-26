# Tomato AI Platform

A production-ready, OpenAI-compatible **multi-provider LLM gateway** built with FastAPI, designed for reliable routing, cost governance, guardrails, observability, and agentic workflows.

## Architecture

```
Client / Refund Agent (OpenAI SDK)
        │  base_url=[http://127.0.0.1:8000/v1](http://127.0.0.1:8000/v1)
        ▼
┌───────────────────────────────────────────────────────────┐
│                 Tomato AI Gateway (FastAPI)               │
│  Auth & RPM/₹ Budget (M3) ─► Guardrails: PII/Policy (M5) │
│        │                                                  │
│        ▼                                                  │
│  Semantic Cache (M4) ──[HIT]──► Instant Response          │
│        │ [MISS]                                           │
│        ▼                                                  │
│  Router, Retries, Circuit Breaker & Chaos Hook (M2)       │
│        ├──► OpenAI                                        │
│        └──► Gemini                                        │
│        │                                                  │
│        └──► Async Trace Queue (M7) ──► Dashboard API      │
└───────────────────────────────────────────────────────────┘
        │                         │
   PostgreSQL (pgvector)        Redis
```

## Features & Milestones

- **M1 — OpenAI-Compatible Gateway:** `POST /v1/chat/completions` with SSE streaming and tool calling (`tools`, `tool_choice`, `tool_calls`).
- **M2 — Routing & Resilience:** Retries with exponential backoff, automatic provider fallback, circuit breakers, and `X-Tomato-Chaos: fail-provider=<name>` chaos testing.
- **M3 — Budgets & Rate Limits:** Per-team API keys, sliding-window RPM rate limits, and token cost accounting in INR (₹) with HTTP `429` enforcement.
- **M4 — Semantic Cache:** Per-team isolated semantic caching with configurable similarity threshold (`0.88`), TTL (`300s`), and local embedding fallback.
- **M5 — Guardrails:** Input PII redaction, per-team blocked-topics policy enforcement, and JSON-schema validation with 1 automatic repair retry.
- **M6 — Prompt Registry & Eval Runner:** Versioned prompt templates (`v1` vs `v2`), zero-downtime promotion, and an eval runner comparing accuracy, latency, and ₹ cost across OpenAI and Gemini.
- **M7 — Observability:** Non-blocking `asyncio.Queue` trace pipeline feeding a live dashboard endpoint (`p50`/`p95` latency, error rate, cache hit rate, spend by team).
- **M8 — Refund-Resolution Agent:** Reference agent (`refund_agent/`) using SQLite (`orders_db.py`) and tool calling that communicates **exclusively** through the Tomato AI Gateway.

## Project Structure

```text
tomato-ai-platform/
├── main.py                    # FastAPI gateway entrypoint
├── eval_runner.py             # M6 prompt eval runner (v1 vs v2)
├── load_test.py               # G2 50-concurrent-stream load test
├── Dockerfile
├── docker-compose.yml         # Gateway + PostgreSQL (pgvector) + Redis
├── requirements.txt
├── .env.example
├── providers/
│   ├── budgets.py             # M3 INR cost calculation & team limits
│   ├── circuit_breaker.py     # M2 circuit breaker
│   ├── guardrails.py          # M5 PII redaction, blocked topics, JSON repair
│   ├── llm.py                 # Multi-provider client routing
│   ├── prompts.py             # M6 versioned prompt registry
│   ├── rate_limiter.py        # Auth & rate limiting dependency
│   ├── security.py            # API key verification
│   ├── semantic_cache.py      # M4 per-team semantic cache
│   └── tracing.py             # M7 async trace pipeline & aggregator
└── refund_agent/
    ├── agent.py               # M8 tool-calling refund agent
    └── orders_db.py           # Mock SQLite orders database
```

## Quick Start

### Option 1: Docker Compose (Recommended)

1. Clone the repository and create your `.env` file:
   ```bash
   git clone [https://github.com/Aditya-singh-dew/tomato-ai-platform.git](https://github.com/Aditya-singh-dew/tomato-ai-platform.git)
   cd tomato-ai-platform
   cp .env.example .env
   ```
   Fill in `OPENAI_API_KEY`, `GEMINI_API_KEY`, and `TOMATO_API_KEY` inside `.env`.

2. Build and start the stack:
   ```bash
   docker compose up --build -d
   ```

3. Verify the gateway is healthy:
   ```bash
   curl [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
   ```

### Option 2: Local Python Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

## Key API Endpoints

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/health` | `GET` | Gateway health check |
| `/health/providers` | `GET` | Circuit breaker status for OpenAI & Gemini |
| `/health/cache` | `GET` | Semantic cache hit/miss stats |
| `/v1/chat
