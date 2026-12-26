import asyncio
from contextlib import asynccontextmanager
import json
import time
import uuid
from typing import Any, Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from eval_runner import run_prompt_eval
from providers.budgets import budget_store, calculate_cost_inr
from providers.circuit_breaker import circuit_breakers
from providers.guardrails import (
    check_blocked_topics,
    redact_pii,
    validate_json_output,
)
from providers.llm import get_provider_candidates
from providers.prompts import prompt_registry
from providers.rate_limiter import authenticate_and_limit
from providers.security import verify_api_key
from providers.semantic_cache import semantic_cache
from providers.tracing import trace_pipeline


def is_retryable_error(error):
    status_code = getattr(error, "status_code", None)
    body = getattr(error, "body", None) or {}

    error_info = (
        body.get("error", {})
        if isinstance(body, dict)
        else {}
    )

    error_code = (
        getattr(error, "code", None)
        or error_info.get("code")
    )

    # Do not retry exhausted account quota
    if error_code == "insufficient_quota":
        return False

    # Retry temporary HTTP failures
    if status_code in (408, 409, 429):
        return True

    if status_code is not None and status_code >= 500:
        return True

    # Retry temporary network failures
    return type(error).__name__ in (
        "APITimeoutError",
        "APIConnectionError",
        "ConnectTimeout",
        "ReadTimeout",
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    trace_pipeline.start_worker()
    yield
    await trace_pipeline.stop_worker()


app = FastAPI(
    title="Tomato AI Platform",
    description="Multi-provider OpenAI-compatible AI Gateway",
    version="2.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5177",
        "http://127.0.0.1:5177",
        "https://tomato-ai-react.onrender.com",
        "<YOUR-FRONTEND-URL>",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatMessage(BaseModel):
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: Optional[str] = None
    tool_calls: Optional[list[dict[str, Any]]] = None
    tool_call_id: Optional[str] = None
    name: Optional[str] = None


class ChatCompletionRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage]
    stream: bool = False
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    tools: Optional[list[dict[str, Any]]] = None
    tool_choice: Optional[Any] = None
    required_json_fields: Optional[list[str]] = None


class EvalTeamRequest(BaseModel):
    rpm: Optional[int] = 60
    budget_inr: Optional[float] = 1000.0
    blocked_topics: Optional[list[str]] = None


class PromptVersionCreate(BaseModel):
    template: str


class PromptEvalRequest(BaseModel):
    prompt_name: str = "refund_assistant"
    versions: Optional[list[int]] = None
    providers: Optional[list[str]] = None


@app.get("/")
def home():
    return {
        "message": "Welcome to Tomato AI Platform!"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "Tomato AI Gateway"
    }


@app.get("/health/providers")
async def provider_health(
    authenticated: bool = Depends(verify_api_key)
):
    return {
        "openai": await circuit_breakers["openai"].get_status(),
        "gemini": await circuit_breakers["gemini"].get_status(),
    }


@app.get("/health/cache")
async def cache_health(
    authenticated: bool = Depends(verify_api_key)
):
    return await semantic_cache.get_stats()


# --- M7: OBSERVABILITY DASHBOARD ---
@app.get("/api/observability/dashboard")
async def observability_dashboard(
    authenticated: bool = Depends(verify_api_key)
):
    return await trace_pipeline.get_dashboard()


# --- EVAL HOOKS ---
@app.get("/api/eval/providers")
async def eval_providers():
    return {
        "providers": list(circuit_breakers.keys())
    }


@app.post("/api/eval/team")
async def eval_create_team(payload: EvalTeamRequest):
    team_key = f"tomato-eval-{uuid.uuid4().hex[:16]}"
    team = await budget_store.create_team(
        api_key=team_key,
        rpm=payload.rpm or 60,
        budget_inr=payload.budget_inr if payload.budget_inr is not None else 1000.0,
        blocked_topics=payload.blocked_topics or [],
    )
    return {
        "api_key": team["api_key"],
        "rpm": team["rpm"],
        "budget_inr": team["budget_inr"],
        "blocked_topics": team["blocked_topics"],
    }


# --- M6: PROMPT REGISTRY & EVAL RUNNER ---
@app.get("/api/prompts")
async def list_all_prompts(authenticated: bool = Depends(verify_api_key)):
    return await prompt_registry.list_prompts()


@app.post("/api/prompts/{name}")
async def create_prompt_version(
    name: str,
    payload: PromptVersionCreate,
    authenticated: bool = Depends(verify_api_key),
):
    return await prompt_registry.create_version(name, payload.template)


@app.post("/api/prompts/{name}/promote/{version}")
async def promote_prompt(
    name: str,
    version: int,
    authenticated: bool = Depends(verify_api_key),
):
    result = await prompt_registry.promote_version(name, version)
    if not result:
        raise HTTPException(status_code=404, detail="Prompt or version not found.")
    return result


@app.post("/api/eval/run")
async def trigger_prompt_eval(
    payload: PromptEvalRequest,
    authenticated: bool = Depends(verify_api_key),
):
    return await run_prompt_eval(
        prompt_name=payload.prompt_name,
        versions=payload.versions,
        providers=payload.providers,
    )


@app.post("/v1/chat/completions")
async def chat_completions(
    request: ChatCompletionRequest,
    authenticated: bool = Depends(authenticate_and_limit),
    authorization: Optional[str] = Header(default=None),
    x_tomato_chaos: Optional[str] = Header(default=None, alias="X-Tomato-Chaos"),
):
    start_time = time.perf_counter()
    request_id = "chatcmpl-" + uuid.uuid4().hex
    created_time = int(time.time())

    # M3: Extract Bearer key & enforce per-key RPM + per-team ₹ budget
    api_key = ""
    if authorization and authorization.startswith("Bearer "):
        api_key = authorization.split(" ", 1)[1].strip()

    allowed, limit_reason = await budget_store.check_limits(api_key)
    if not allowed:
        raise HTTPException(status_code=429, detail=limit_reason)

    team = await budget_store.get_team(api_key)
    team_blocked_topics = team["blocked_topics"] if team else None
    team_cache_key = api_key or "default-team"

    # Parse Chaos Header (e.g. X-Tomato-Chaos: fail-provider=gemini)
    chaos_fail_provider = None
    if x_tomato_chaos and x_tomato_chaos.startswith("fail-provider="):
        chaos_fail_provider = x_tomato_chaos.split("=", 1)[1].strip()

    # Select provider candidates
    try:
        provider_candidates = get_provider_candidates(request.model)
    except ValueError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        )

    # Guardrail 1: PII Redaction (preserves tool_calls & tool metadata)
    messages = []
    for msg in request.messages:
        msg_dict = msg.model_dump(exclude_none=True)
        if msg_dict.get("content") is not None:
            msg_dict["content"] = redact_pii(msg_dict["content"])
        messages.append(msg_dict)

    # Guardrail 2: Blocked Topics Policy (uses team's blocked topics if set)
    blocked_topic = check_blocked_topics(messages, team_blocked_topics)
    if blocked_topic:
        raise HTTPException(
            status_code=400,
            detail=f"Request blocked by policy: topic '{blocked_topic}' is not allowed."
        )

    # M4: Semantic Cache Lookup (isolated per team, skipped for streams/tool calls)
    if not request.stream and not request.tools:
        cached = await semantic_cache.get(
            team_key=team_cache_key,
            messages=messages,
            model=request.model,
        )
        if cached:
            print(
                f"[CACHE HIT] similarity={cached['similarity']} "
                f"team={team_cache_key[:12]}"
            )
            # M7: Emit cache-hit trace (non-blocking)
            trace_pipeline.emit({
                "request_id": request_id,
                "team": team_cache_key[:12],
                "route": request.model,
                "provider": "semantic-cache",
                "model": cached["response"].get("model"),
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cost_inr": 0.0,
                "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
                "cache_hit": True,
                "fallback_used": False,
                "status": "ok",
            })
            return cached["response"]

    def build_params(candidate_model: str, candidate_provider: str) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": candidate_model,
            "messages": messages,
        }
        if request.temperature is not None:
            params["temperature"] = request.temperature
        if request.max_tokens is not None:
            if candidate_provider == "openai":
                params["max_completion_tokens"] = request.max_tokens
            else:
                params["max_tokens"] = request.max_tokens
        if request.tools:
            params["tools"] = request.tools
        if request.tool_choice is not None:
            params["tool_choice"] = request.tool_choice
        return params

    # STREAMING RESPONSE WITH FALLBACK, CIRCUIT BREAKER & CHAOS HOOK
    if request.stream:
        provider_stream = None
        selected_provider = None
        selected_model = None
        selected_breaker = None

        for candidate_client, candidate_model, candidate_provider in provider_candidates:
            if chaos_fail_provider and candidate_provider == chaos_fail_provider:
                print(f"[CHAOS] Simulating failure for {candidate_provider}. Falling back...")
                continue

            breaker = circuit_breakers[candidate_provider]
            allowed = await breaker.allow_request()

            if not allowed:
                print(f"Circuit OPEN for {candidate_provider}. Skipping.")
                continue

            candidate_parameters = build_params(candidate_model, candidate_provider)

            for attempt in range(3):
                try:
                    print(
                        f"Starting {candidate_provider} stream, "
                        f"attempt {attempt + 1}/3"
                    )

                    provider_stream = await candidate_client.chat.completions.create(
                        **candidate_parameters,
                        stream=True
                    )

                    selected_provider = candidate_provider
                    selected_model = candidate_model
                    selected_breaker = breaker
                    break

                except Exception as error:
                    print(
                        f"{candidate_provider} stream setup failed: "
                        f"{type(error).__name__}: {error}"
                    )

                    if not is_retryable_error(error):
                        break

                    if attempt < 2:
                        await asyncio.sleep(2 ** attempt)

            if provider_stream is not None:
                break

            await breaker.record_failure()

        if provider_stream is None:
            trace_pipeline.emit({
                "request_id": request_id,
                "team": team_cache_key[:12],
                "route": request.model,
                "provider": None,
                "model": None,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "cost_inr": 0.0,
                "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
                "cache_hit": False,
                "fallback_used": len(provider_candidates) > 1,
                "status": "error",
            })
            raise HTTPException(
                status_code=502,
                detail="No available provider could start the stream."
            )

        async def generate_stream():
            role_chunk = {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": created_time,
                "model": selected_model,
                "choices": [{
                    "index": 0,
                    "delta": {"role": "assistant"},
                    "finish_reason": None
                }]
            }

            yield f"data: {json.dumps(role_chunk)}\n\n"

            finish_reason = "stop"

            try:
                async for chunk in provider_stream:
                    if not chunk.choices:
                        continue

                    choice = chunk.choices[0]
                    delta_payload: dict[str, Any] = {}

                    if choice.delta.content:
                        delta_payload["content"] = choice.delta.content

                    if getattr(choice.delta, "tool_calls", None):
                        delta_payload["tool_calls"] = [
                            tc.model_dump(exclude_none=True)
                            for tc in choice.delta.tool_calls
                        ]

                    if delta_payload:
                        output_chunk = {
                            "id": request_id,
                            "object": "chat.completion.chunk",
                            "created": created_time,
                            "model": selected_model,
                            "choices": [{
                                "index": 0,
                                "delta": delta_payload,
                                "finish_reason": None
                            }]
                        }
                        yield f"data: {json.dumps(output_chunk)}\n\n"

                    if choice.finish_reason:
                        finish_reason = choice.finish_reason

                await selected_breaker.record_success()

                trace_pipeline.emit({
                    "request_id": request_id,
                    "team": team_cache_key[:12],
                    "route": request.model,
                    "provider": selected_provider,
                    "model": selected_model,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "cost_inr": 0.0,
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
                    "cache_hit": False,
                    "fallback_used": (
                        provider_candidates[0][2] != selected_provider
                        if provider_candidates else False
                    ),
                    "status": "ok",
                })

                final_chunk = {
                    "id": request_id,
                    "object": "chat.completion.chunk",
                    "created": created_time,
                    "model": selected_model,
                    "choices": [{
                        "index": 0,
                        "delta": {},
                        "finish_reason": finish_reason
                    }]
                }

                yield f"data: {json.dumps(final_chunk)}\n\n"
                yield "data: [DONE]\n\n"

            except Exception as error:
                await selected_breaker.record_failure()

                trace_pipeline.emit({
                    "request_id": request_id,
                    "team": team_cache_key[:12],
                    "route": request.model,
                    "provider": selected_provider,
                    "model": selected_model,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "cost_inr": 0.0,
                    "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
                    "cache_hit": False,
                    "fallback_used": (
                        provider_candidates[0][2] != selected_provider
                        if provider_candidates else False
                    ),
                    "status": "error",
                })

                print(
                    f"{selected_provider} stream interrupted: "
                    f"{type(error).__name__}: {error}"
                )

                error_event = {
                    "error": {
                        "message": "The provider stream was interrupted.",
                        "type": "server_error"
                    }
                }

                yield f"data: {json.dumps(error_event)}\n\n"
                yield "data: [DONE]\n\n"

        return StreamingResponse(
            generate_stream(),
            media_type="text/event-stream"
        )

    # NORMAL RESPONSE WITH RETRIES, FALLBACK, CIRCUIT BREAKER & CHAOS HOOK
    response = None
    last_error = None
    actual_model = None
    actual_provider = None
    selected_client = None
    selected_params = None

    for candidate_client, candidate_model, candidate_provider in provider_candidates:
        if chaos_fail_provider and candidate_provider == chaos_fail_provider:
            print(f"[CHAOS] Simulating failure for {candidate_provider}. Falling back...")
            continue

        breaker = circuit_breakers[candidate_provider]
        allowed = await breaker.allow_request()

        if not allowed:
            print(
                f"Circuit OPEN for {candidate_provider}. "
                "Skipping provider."
            )
            continue

        candidate_parameters = build_params(candidate_model, candidate_provider)
        provider_succeeded = False

        for attempt in range(3):
            try:
                print(
                    f"Trying {candidate_provider}, "
                    f"attempt {attempt + 1}/3"
                )

                response = await candidate_client.chat.completions.create(
                    **candidate_parameters
                )

                actual_model = candidate_model
                actual_provider = candidate_provider
                selected_client = candidate_client
                selected_params = candidate_parameters
                provider_succeeded = True

                await breaker.record_success()
                print(f"Successful provider: {actual_provider}")
                break

            except Exception as error:
                last_error = error
                print(
                    f"{candidate_provider} failed: "
                    f"{type(error).__name__}: {error}"
                )

                if not is_retryable_error(error):
                    print("Permanent error. Moving to next provider.")
                    break

                if attempt < 2:
                    delay = 2 ** attempt
                    print(f"Retrying in {delay} seconds...")
                    await asyncio.sleep(delay)

        if provider_succeeded:
            break

        await breaker.record_failure()

    if response is None:
        # M7: Emit error trace (non-blocking)
        trace_pipeline.emit({
            "request_id": request_id,
            "team": team_cache_key[:12],
            "route": request.model,
            "provider": None,
            "model": None,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "cost_inr": 0.0,
            "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
            "cache_hit": False,
            "fallback_used": len(provider_candidates) > 1,
            "status": "error",
        })
        raise HTTPException(
            status_code=502,
            detail="All available AI providers failed or are unavailable."
        )

    usage = response.usage
    prompt_tokens = usage.prompt_tokens if usage else 0
    completion_tokens = usage.completion_tokens if usage else 0
    total_tokens = usage.total_tokens if usage else 0

    message_obj = response.choices[0].message
    content = message_obj.content
    tool_calls = (
        [tc.model_dump(exclude_none=True) for tc in message_obj.tool_calls]
        if getattr(message_obj, "tool_calls", None)
        else None
    )

    # Guardrail 3: JSON-Schema Validation with 1 Automatic Repair Retry
    if request.required_json_fields and content is not None and not tool_calls:
        is_valid, _, error_msg = validate_json_output(
            content, request.required_json_fields
        )
        if not is_valid and selected_client and selected_params:
            print(f"JSON validation failed ({error_msg}). Running 1 repair retry...")
            repair_messages = messages + [
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": (
                        f"Your previous output failed validation: {error_msg}. "
                        f"Return ONLY a valid JSON object containing these keys: "
                        f"{', '.join(request.required_json_fields)}. No markdown fences."
                    ),
                },
            ]
            repair_params = {
                **selected_params,
                "messages": repair_messages,
            }
            try:
                repair_response = await selected_client.chat.completions.create(
                    **repair_params
                )
                content = repair_response.choices[0].message.content or ""
                if repair_response.usage:
                    prompt_tokens += repair_response.usage.prompt_tokens
                    completion_tokens += repair_response.usage.completion_tokens
                    total_tokens += repair_response.usage.total_tokens
            except Exception as repair_error:
                print(f"JSON repair retry failed: {repair_error}")

    # M3: Record real token usage & ₹ cost for the team
    await budget_store.record_usage(
        api_key=api_key,
        provider=actual_provider,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )

    # M7: Emit success trace (non-blocking)
    cost_inr = calculate_cost_inr(actual_provider, prompt_tokens, completion_tokens)
    trace_pipeline.emit({
        "request_id": request_id,
        "team": team_cache_key[:12],
        "route": request.model,
        "provider": actual_provider,
        "model": actual_model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_inr": cost_inr,
        "latency_ms": round((time.perf_counter() - start_time) * 1000, 2),
        "cache_hit": False,
        "fallback_used": (
            provider_candidates[0][2] != actual_provider
            if provider_candidates else False
        ),
        "status": "ok",
    })

    response_message: dict[str, Any] = {
        "role": "assistant",
        "content": content,
    }
    if tool_calls:
        response_message["tool_calls"] = tool_calls

    result_payload = {
        "id": request_id,
        "object": "chat.completion",
        "created": created_time,
        "model": actual_model,
        "choices": [{
            "index": 0,
            "message": response_message,
            "finish_reason": response.choices[0].finish_reason
        }],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens
        }
    }

    # M4: Save response in semantic cache for future similar queries
    if not request.tools:
        await semantic_cache.set(
            team_key=team_cache_key,
            messages=messages,
            model=request.model,
            response=result_payload,
        )

    return result_payload