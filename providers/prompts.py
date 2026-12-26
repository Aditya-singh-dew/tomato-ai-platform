import asyncio
import time
from typing import Any, Optional


class PromptRegistry:
    def __init__(self):
        self._lock = asyncio.Lock()
        # prompt_name -> { "active_version": int, "versions": { version_num: { ... } } }
        self._prompts: dict[str, dict[str, Any]] = {}

        # Seed default refund_assistant v1 and v2 for immediate testing
        self._seed_defaults()

    def _seed_defaults(self):
        self._prompts["refund_assistant"] = {
            "active_version": 1,
            "versions": {
                1: {
                    "version": 1,
                    "template": (
                        "You are a refund assistant for Tomato. "
                        "Answer the customer's question about order {{order_id}}: {{issue}}"
                    ),
                    "created_at": time.time(),
                },
                2: {
                    "version": 2,
                    "template": (
                        "You are a senior Tomato refund specialist. "
                        "Always verify order {{order_id}} first, be polite, never promise "
                        "an unverified refund, and explain the next step clearly. "
                        "Customer issue: {{issue}}"
                    ),
                    "created_at": time.time(),
                },
            },
        }

    async def create_version(self, name: str, template: str) -> dict[str, Any]:
        async with self._lock:
            entry = self._prompts.setdefault(
                name, {"active_version": 1, "versions": {}}
            )
            next_version = max(entry["versions"].keys(), default=0) + 1
            version_obj = {
                "version": next_version,
                "template": template,
                "created_at": time.time(),
            }
            entry["versions"][next_version] = version_obj
            if next_version == 1:
                entry["active_version"] = 1
            return {
                "name": name,
                "active_version": entry["active_version"],
                **version_obj,
            }

    async def promote_version(self, name: str, version: int) -> Optional[dict[str, Any]]:
        async with self._lock:
            entry = self._prompts.get(name)
            if not entry or version not in entry["versions"]:
                return None
            entry["active_version"] = version
            return {
                "name": name,
                "active_version": version,
                "promoted": True,
            }

    async def get_prompt(
        self, name: str, version: Optional[int] = None
    ) -> Optional[dict[str, Any]]:
        async with self._lock:
            entry = self._prompts.get(name)
            if not entry:
                return None
            target_version = version if version is not None else entry["active_version"]
            v_obj = entry["versions"].get(target_version)
            if not v_obj:
                return None
            return {
                "name": name,
                "active_version": entry["active_version"],
                **v_obj,
            }

    async def list_prompts(self) -> dict[str, Any]:
        async with self._lock:
            return self._prompts

    @staticmethod
    def render(template: str, variables: dict[str, str]) -> str:
        rendered = template
        for key, value in variables.items():
            rendered = rendered.replace(f"{{{{{key}}}}}", str(value))
        return rendered


prompt_registry = PromptRegistry()