
import os
from dotenv import load_dotenv
from openai import AsyncOpenAI

# Load environment variables
load_dotenv()

# Read API keys
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Read model names
OPENAI_MODEL = os.getenv("OPENAI_MODEL")
GEMINI_MODEL = os.getenv("GEMINI_MODEL")

DEFAULT_PROVIDER = os.getenv("DEFAULT_PROVIDER", "openai")

# OpenAI client
openai_client = (
    AsyncOpenAI(api_key=OPENAI_API_KEY)
    if OPENAI_API_KEY else None
)

# Gemini client using Google's OpenAI-compatible endpoint
gemini_client = (
    AsyncOpenAI(
        api_key=GEMINI_API_KEY,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
    )
    if GEMINI_API_KEY else None
)
def get_provider_candidates(requested_model):
    requested_model = (requested_model or "auto").lower()
    default = DEFAULT_PROVIDER.strip().lower()

    if default not in ("openai", "gemini"):
        raise ValueError(
            "DEFAULT_PROVIDER must be openai or gemini."
        )

    if requested_model in ("openai", "gemini"):
        providers = [requested_model]

    elif requested_model == "auto":
        secondary = "gemini" if default == "openai" else "openai"
        providers = [default, secondary]

    else:
        raise ValueError(
            "Model must be openai, gemini, or auto."
        )

    configured = {
        "openai": (openai_client, OPENAI_MODEL),
        "gemini": (gemini_client, GEMINI_MODEL),
    }

    candidates = []

    for provider in providers:
        client, model = configured[provider]

        if client is not None and model:
            candidates.append((client, model, provider))

    if not candidates:
        raise ValueError(
            "No requested AI provider is configured. "
            "Check your API keys and model names."
        )

    if requested_model != "auto" and len(candidates) == 0:
        raise ValueError(
            f"{requested_model} is not configured."
        )

    return candidates

def get_provider(requested_model):

    if requested_model == "openai":
        provider = "openai"

    elif requested_model == "gemini":
        provider = "gemini"

    else:
        provider = DEFAULT_PROVIDER

    if provider == "openai":
        client = openai_client
        model = OPENAI_MODEL

    elif provider == "gemini":
        client = gemini_client
        model = GEMINI_MODEL

    else:
        raise ValueError("Invalid DEFAULT_PROVIDER configuration.")

    if client is None or not model:
        raise ValueError(
            f"{provider} is not configured. Check your .env file."
        )

    return client, model, provider
