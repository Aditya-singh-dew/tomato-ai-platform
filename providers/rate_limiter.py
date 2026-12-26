from fastapi import Depends
from providers.security import verify_api_key
import asyncio
import hashlib
import time

from collections import defaultdict, deque
from fastapi import HTTPException, Request


REQUESTS_PER_MINUTE = 10
REQUESTS_PER_HOUR = 100

request_history = defaultdict(deque)
rate_limit_lock = asyncio.Lock()


def get_client_id(request: Request):
    authorization = request.headers.get("Authorization", "")

    # Store a hash, never the actual API key.
    return hashlib.sha256(
        authorization.encode()
    ).hexdigest()


async def check_rate_limit(request: Request):

    client_id = get_client_id(request)
    now = time.monotonic()

    async with rate_limit_lock:

        history = request_history[client_id]

        # Remove requests older than one hour.
        while history and now - history[0] >= 3600:
            history.popleft()

        minute_count = sum(
            1 for timestamp in history
            if now - timestamp < 60
        )

        hour_count = len(history)

        if minute_count >= REQUESTS_PER_MINUTE:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded: maximum 10 requests per minute."
            )

        if hour_count >= REQUESTS_PER_HOUR:
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded: maximum 100 requests per hour."
            )

        history.append(now)

async def authenticate_and_limit(
    request: Request,
    authenticated: bool = Depends(verify_api_key)
):
    await check_rate_limit(request)
    return authenticated