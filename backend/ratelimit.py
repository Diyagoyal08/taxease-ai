"""A small per-user rate limit, kept in memory.

It protects the language-model credits from one person asking in a loop. Limits are counted per
backend process, so with several worker processes each one keeps its own count.
"""
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException

from auth import require_user


class RateLimiter:
    def __init__(self, max_calls, window_seconds, prune_every=500):
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self.prune_every = prune_every
        self._calls = defaultdict(deque)
        self._calls_since_prune = 0

    def _prune(self, now):
        """Forget everyone whose last call is older than the window, so memory does not grow forever."""
        self._calls_since_prune = 0
        idle = [key for key, calls in self._calls.items() if not calls or now - calls[-1] >= self.window_seconds]
        for key in idle:
            del self._calls[key]

    def __call__(self, user: dict | None = Depends(require_user)):
        key = user["id"] if user else "anonymous"
        now = time.monotonic()
        self._calls_since_prune += 1
        if self._calls_since_prune >= self.prune_every:
            self._prune(now)
        calls = self._calls[key]
        while calls and now - calls[0] >= self.window_seconds:
            calls.popleft()
        if len(calls) >= self.max_calls:
            wait = int(self.window_seconds - (now - calls[0])) + 1
            raise HTTPException(
                status_code=429,
                detail=f"You have asked a lot of questions. Please wait about {max(1, wait // 60)} minute(s).",
                headers={"Retry-After": str(wait)},
            )
        calls.append(now)
