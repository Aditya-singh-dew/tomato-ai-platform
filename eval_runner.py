import time
from typing import Any

from providers.budgets import calculate_cost_inr
from providers.llm import get_provider_candidates
from providers.prompts import prompt_registry

# Sample evaluation dataset for the refund assistant
DEFAULT_EVAL_DATASET = [
    {
        "variables": {"order_id": "ORD-101", "issue": "Received a damaged phone"},
        "expected_keywords": ["order", "verify", "ORD-101"],
    },
    {
        "variables": {"order_id": "ORD-202", "issue": "Where is my refund?"},
        "expected_keywords": ["ORD-202", "next step"],
    },
]


async def run_prompt_eval(
    prompt_name: str = "refund_assistant",
    versions: list[int] | None = None,
    providers: list[str] | None = None,
    dataset: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    versions_to_test = versions or [1, 2]
    providers_to_test = providers or ["openai", "gemini"]
    cases = dataset or DEFAULT_EVAL_DATASET

    results = []

    for version in versions_to_test:
        prompt_obj = await prompt_registry.get_prompt(prompt_name, version=version)
        if not prompt_obj:
            continue

        for provider_name in providers_to_test:
            candidates = get_provider_candidates(provider_name)
            client, model_name, actual_provider = candidates[0]

            total_latency_ms = 0.0
            total_cost_inr = 0.0
            passed_cases = 0

            for case in cases:
                rendered_text = prompt_registry.render(
                    prompt_obj["template"], case["variables"]
                )
                start = time.perf_counter()
                try:
                    resp = await client.chat.completions.create(
                        model=model_name,
                        messages=[{"role": "user", "content": rendered_text}],
                    )
                    latency_ms = (time.perf_counter() - start) * 1000
                    output = (resp.choices[0].message.content or "").lower()

                    usage = resp.usage
                    prompt_tokens = usage.prompt_tokens if usage else 0
                    completion_tokens = usage.completion_tokens if usage else 0
                    cost = calculate_cost_inr(
                        actual_provider, prompt_tokens, completion_tokens
                    )

                    # Simple keyword accuracy check
                    matched = any(
                        kw.lower() in output for kw in case["expected_keywords"]
                    )
                    if matched:
                        passed_cases += 1

                    total_latency_ms += latency_ms
                    total_cost_inr += cost
                except Exception as err:
                    print(f"[EVAL ERROR] {provider_name} v{version}: {err}")

            count = len(cases)
            results.append(
                {
                    "prompt": prompt_name,
                    "version": version,
                    "provider": actual_provider,
                    "model": model_name,
                    "accuracy_percent": round((passed_cases / count) * 100, 1)
                    if count
                    else 0.0,
                    "avg_latency_ms": round(total_latency_ms / count, 2)
                    if count
                    else 0.0,
                    "total_cost_inr": round(total_cost_inr, 6),
                }
            )

    return {
        "prompt_name": prompt_name,
        "cases_evaluated": len(cases),
        "comparison": results,
    }