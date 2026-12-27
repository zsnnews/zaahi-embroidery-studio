"""Project tokens, access-tier tokens, rate limiting, client IP handling."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from .config import settings, TIERS


def new_project_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()


def check_project_token(request: Request, token_hash: str) -> None:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Missing project token.")
    given = hashlib.sha256(auth[7:].strip().encode()).hexdigest()
    if not hmac.compare_digest(given, token_hash):
        # Same response as an unknown project, so ids cannot be probed.
        raise HTTPException(404, "Project not found.")


def _sign(payload: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]


def issue_tier_token(code: str) -> str | None:
    for pair in settings.ACCESS_CODES:
        if ":" not in pair:
            continue
        tier, expected = pair.split(":", 1)
        if tier in TIERS and hmac.compare_digest(code.strip().encode(), expected.encode()):
            exp = int(time.time()) + 30 * 86400
            payload = f"{tier}.{exp}"
            return base64.urlsafe_b64encode(f"{payload}.{_sign(payload)}".encode()).decode()
    return None


def tier_from_request(request: Request) -> str:
    raw = request.headers.get("x-zes-access", "")
    if not raw:
        return "customer"
    try:
        tier, exp, sig = base64.urlsafe_b64decode(raw.encode()).decode().split(".")
    except Exception:
        return "customer"
    if tier in TIERS and int(exp) > time.time() and hmac.compare_digest(sig, _sign(f"{tier}.{exp}")):
        return tier
    return "customer"


def client_ip(request: Request) -> str:
    if settings.TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """Sliding one-hour window per (ip, bucket). In-memory: run one instance."""

    def __init__(self):
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def hit(self, request: Request, bucket: str, per_hour: int, tier: str = "customer"):
        limit = per_hour * TIERS.get(tier, TIERS["customer"])["rate_multiplier"]
        key = (client_ip(request), bucket)
        now = time.time()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < now - 3600:
                q.popleft()
            if len(q) >= limit:
                retry = int(3600 - (now - q[0])) + 1
                raise HTTPException(429, f"Too many requests. Try again in {max(1, retry // 60)} min.",
                                    headers={"Retry-After": str(retry)})
            q.append(now)


limiter = RateLimiter()
jobs = threading.BoundedSemaphore(settings.MAX_CONCURRENT_JOBS)


class job_slot:
    """Limit concurrent heavy jobs (analysis, digitizing)."""

    def __enter__(self):
        if not jobs.acquire(timeout=45):
            raise HTTPException(503, "The digitizing engine is busy. Please try again in a moment.")
        return self

    def __exit__(self, *exc):
        jobs.release()
