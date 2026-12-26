import asyncio
import time
from typing import Optional

# Approximate pricing in INR (₹) per 1,000 tokens
# Update these anytime to match your exact provider billing
MODEL_PRICING_INR_PER_1K = {
    "openai": {"input": 0.25, "output": 1.00},
    "gemini": {"input": 0.08, "output": 0.30},
}


def calculate_cost_inr(
    provider: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    rates = MODEL_PRICING_INR_PER_1K.get(
        provider, {"input": 0.15, "output": 0.60}
    )
    input_cost = (prompt_tokens / 1000.0) * rates["input"]
    output_cost = (completion_tokens / 1000.0) * rates["output"]
    return round(input_cost + output_cost, 6)


class TeamBudgetStore:
    def __init__(self):
        self._lock = asyncio.Lock()
        # api_key -> team dict
        self.teams: dict[str, dict] = {}
        # api_key -> list of request timestamps (epoch seconds)
        self.request_logs: dict[str, list[float]] = {}

    async def create_team(
        self,
        api_key: str,
        rpm: int = 60,
        budget_inr: float = 1000.0,
        blocked_topics: Optional[list[str]] = None,
    ) -> dict:
        async with self._lock:
            team = {
                "api_key": api_key,
                "rpm": rpm,
                "budget_inr": float(budget_inr),
                "spent_inr": 0.0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "requests": 0,
                "blocked_topics": blocked_topics or [],
            }
            self.teams[api_key] = team
            self.request_logs[api_key] = []
            return team

    async def get_team(self, api_key: str) -> Optional[dict]:
        async with self._lock:
            return self.teams.get(api_key)

    async def check_limits(self, api_key: str) -> tuple[bool, Optional[str]]:
        """
        Checks both per-key RPM and per-team ₹ budget.
        Returns (allowed, error_reason).
        """
        async with self._lock:
            team = self.teams.get(api_key)
            if not team:
                # Key not created via /api/eval/team (e.g. your default .env key)
                return True, None

            # 1. Check ₹ budget
            if team["spent_inr"] >= team["budget_inr"]:
                return (
                    False,
                    f"Team budget exhausted (₹{team['spent_inr']:.4f} / ₹{team['budget_inr']:.2f}).",
                )

            # 2. Check RPM (sliding 60-second window)
            now = time.time()
            window_start = now - 60.0
            timestamps = [t for t in self.request_logs.get(api_key, []) if t > window_start]

            if len(timestamps) >= team["rpm"]:
                return (
                    False,
                    f"Rate limit exceeded ({team['rpm']} requests per minute).",
                )

            timestamps.append(now)
            self.request_logs[api_key] = timestamps
            return True, None

    async def record_usage(
        self,
        api_key: str,
        provider: str,
        prompt_tokens: int,
        completion_tokens: int,
    ) -> dict:
        cost_inr = calculate_cost_inr(provider, prompt_tokens, completion_tokens)
        async with self._lock:
            team = self.teams.get(api_key)
            if team:
                team["prompt_tokens"] += prompt_tokens
                team["completion_tokens"] += completion_tokens
                team["total_tokens"] += prompt_tokens + completion_tokens
                team["spent_inr"] = round(team["spent_inr"] + cost_inr, 6)
                team["requests"] += 1
            return {
                "cost_inr": cost_inr,
                "remaining_budget_inr": round(
                    team["budget_inr"] - team["spent_inr"], 6
                )
                if team
                else None,
            }


budget_store = TeamBudgetStore()
