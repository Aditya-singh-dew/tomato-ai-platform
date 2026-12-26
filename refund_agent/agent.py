import json
import os
from openai import OpenAI

from refund_agent.orders_db import get_order, init_db, process_refund

# Point the OpenAI SDK ONLY to your Tomato AI Gateway
GATEWAY_BASE_URL = os.getenv("TOMATO_GATEWAY_URL", "http://127.0.0.1:8000/v1")
TOMATO_API_KEY = os.getenv("TOMATO_API_KEY", "your_gateway_api_key")

client = OpenAI(
    base_url=GATEWAY_BASE_URL,
    api_key=TOMATO_API_KEY,
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "check_order_status",
            "description": "Look up an order's delivery status, amount in INR, and refund eligibility.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order ID, e.g. ORD-101",
                    }
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "issue_refund",
            "description": "Approve and process a refund for an eligible order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order ID to refund, e.g. ORD-101",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Short reason for the refund",
                    },
                },
                "required": ["order_id", "reason"],
            },
        },
    },
]


def execute_tool(name: str, arguments: dict) -> str:
    if name == "check_order_status":
        return json.dumps(get_order(arguments["order_id"]))
    if name == "issue_refund":
        return json.dumps(process_refund(arguments["order_id"], arguments["reason"]))
    return json.dumps({"error": f"Unknown tool: {name}"})


def run_refund_agent(user_message: str) -> str:
    messages = [
        {
            "role": "system",
            "content": (
                "You are Tomato's automated refund-resolution agent. "
                "Always call check_order_status before deciding on a refund. "
                "Only call issue_refund if the order is eligible and not already refunded."
            ),
        },
        {"role": "user", "content": user_message},
    ]

    for step in range(4):
        response = client.chat.completions.create(
            model="auto",
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
        )

        msg = response.choices[0].message

        if not msg.tool_calls:
            return msg.content or "Done."

        # Append assistant's tool-call message
        messages.append(
            {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    tc.model_dump(exclude_none=True) for tc in msg.tool_calls
                ],
            }
        )

        # Execute each requested tool locally and send the result back
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments)
            print(f"[AGENT TOOL] {tc.function.name}({args})")
            tool_output = execute_tool(tc.function.name, args)
            print(f"[TOOL RESULT] {tool_output}")
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": tc.function.name,
                    "content": tool_output,
                }
            )

    return "Reached maximum tool-calling steps without a final answer."


if __name__ == "__main__":
    init_db()
    print("=== Test 1: Eligible Order (ORD-101) ===")
    print(run_refund_agent("I want a refund for order ORD-101. My phone is 9876543210."))

    print("\n=== Test 2: Ineligible Order (ORD-102) ===")
    print(run_refund_agent("Please refund order ORD-102."))