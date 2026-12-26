import os
import hmac

from dotenv import load_dotenv
from fastapi import Header, HTTPException, status

load_dotenv()

TOMATO_API_KEY = os.getenv("TOMATO_API_KEY")


def verify_api_key(
    authorization: str | None = Header(default=None)
):
    if not TOMATO_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Gateway authentication is not configured."
        )

    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API key.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    parts = authorization.split(" ", 1)

    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization format.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    supplied_key = parts[1].strip()

    if not supplied_key or not hmac.compare_digest(
        supplied_key,
        TOMATO_API_KEY
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return True
