
import json
import re
from typing import Any, Optional
def redact_pii(text):
    # Hide email addresses
    text = re.sub(
        r'[\w.-]+@[\w.-]+\.\w+',
        '[EMAIL]',
        text
    )

    # Hide Indian phone numbers
    text = re.sub(
        r'(?<!\d)(?:\+91[- ]?)?[6-9]\d{9}(?!\d)',
        '[PHONE]',
        text
    )

    # Hide Aadhaar numbers
    text = re.sub(
        r'\b\d{4}[- ]?\d{4}[- ]?\d{4}\b',
        '[AADHAAR]',
        text
    )

    return text



# --- Keep your existing redact_pii function here ---
# (Make sure it handles phone, email, Aadhaar, and PAN patterns)
def redact_pii(text: str) -> str:
    if not text:
        return text
    # Email
    text = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
        "[EMAIL_REDACTED]",
        text,
    )
    # Indian phone numbers (10 digits, optional +91)
    text = re.sub(
        r"(?:\+91[\-\s]?)?[6-9]\d{9}\b",
        "[PHONE_REDACTED]",
        text,
    )
    # Aadhaar pattern (12 digits, optional spaces/hyphens)
    text = re.sub(
        r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b",
        "[AADHAAR_REDACTED]",
        text,
    )
    # PAN pattern (5 letters, 4 digits, 1 letter)
    text = re.sub(
        r"\b[A-Z]{5}\d{4}[A-Z]\b",
        "[PAN_REDACTED]",
        text,
    )
    return text


# --- NEW: Blocked Topics Policy ---
DEFAULT_BLOCKED_TOPICS = [
    "competitor secrets",
    "credit card fraud",
    "bypass refund policy",
]


def check_blocked_topics(
    messages: list[dict],
    blocked_topics: Optional[list[str]] = None,
) -> Optional[str]:
    """
    Returns the matched blocked topic if any message violates policy,
    otherwise returns None.
    """
    topics = blocked_topics if blocked_topics is not None else DEFAULT_BLOCKED_TOPICS
    combined_text = " ".join(m.get("content", "") for m in messages).lower()

    for topic in topics:
        if topic.lower() in combined_text:
            return topic

    return None


# --- NEW: JSON Schema Validation ---
def validate_json_output(content: str, required_fields: list[str]) -> tuple[bool, Any, str]:
    """
    Checks if `content` is valid JSON and contains all `required_fields`.
    Returns: (is_valid, parsed_json_or_none, error_message)
    """
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        return False, None, f"Invalid JSON syntax: {e.msg}"

    if not isinstance(data, dict):
        return False, None, "Expected a JSON object."

    missing = [field for field in required_fields if field not in data]
    if missing:
        return False, None, f"Missing required fields: {', '.join(missing)}"

    return True, data, ""