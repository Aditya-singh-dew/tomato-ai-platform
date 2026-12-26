import asyncio
import time


class CircuitBreaker:

    def __init__(
        self,
        failure_threshold=3,
        recovery_timeout=30
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout

        self.state = "closed"
        self.failure_count = 0
        self.opened_at = None
        self.probe_in_progress = False

        self.lock = asyncio.Lock()

    async def allow_request(self):

        async with self.lock:

            if self.state == "closed":
                return True

            if self.state == "open":

                elapsed = time.monotonic() - self.opened_at

                if elapsed < self.recovery_timeout:
                    return False

                self.state = "half-open"

            if self.state == "half-open":

                if self.probe_in_progress:
                    return False

                self.probe_in_progress = True
                return True

            return False

    async def record_success(self):

        async with self.lock:

            self.state = "closed"
            self.failure_count = 0
            self.opened_at = None
            self.probe_in_progress = False

    async def record_failure(self):

        async with self.lock:

            self.failure_count += 1
            self.probe_in_progress = False

            if (
                self.state == "half-open"
                or self.failure_count >= self.failure_threshold
            ):
                self.state = "open"
                self.opened_at = time.monotonic()

    async def get_status(self):

        async with self.lock:

            return {
                "state": self.state,
                "failure_count": self.failure_count,
                "failure_threshold": self.failure_threshold
            }


# One independent circuit breaker per provider

circuit_breakers = {
    "openai": CircuitBreaker(),
    "gemini": CircuitBreaker()
}