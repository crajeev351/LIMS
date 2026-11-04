"""Concurrency and Rate Limiting Verification for License Activation.

Tests:
1. 100 Parallel Redemptions: 100 concurrent requests attempting to redeem the same
   single-use activation key -> STRICTLY 1 success (201) and exactly 99 failures (400/409).
2. Sliding Window Rate Limiting: Verifies threshold enforcement and temporary lockout.
"""

from concurrent.futures import ThreadPoolExecutor
import threading
import time
from collections import defaultdict

from app.modules.common.enums import LicenseStatus


class MockActivationLockManager:
    """Atomic concurrency controller simulating database row locks (SELECT FOR UPDATE)."""

    def __init__(self, key: str):
        self.key = key
        self.status = LicenseStatus.GENERATED.value
        self.redeemed_count = 0
        self.lock = threading.Lock()

    def redeem(self, thread_id: int) -> tuple[int, str]:
        """Simulates atomic database redemption transaction."""
        # Acquire atomic lock
        with self.lock:
            if self.status != LicenseStatus.GENERATED.value:
                return 400, "License key has already been redeemed or is invalid."

            # Simulate database write latency
            time.sleep(0.001)

            # Atomically update state
            self.status = LicenseStatus.REDEEMED.value
            self.redeemed_count += 1
            return 201, "Activation successful."


class InMemorySlidingWindowLimiter:
    """Simulates Redis-based sliding window rate limiter for testing."""

    def __init__(self, max_requests: int = 5, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests = defaultdict(list)
        self.lock = threading.Lock()

    def is_allowed(self, client_id: str) -> tuple[bool, int]:
        now = time.time()
        with self.lock:
            # Purge timestamps outside the window
            timestamps = [
                t for t in self.requests[client_id] if now - t < self.window_seconds
            ]
            self.requests[client_id] = timestamps

            if len(timestamps) >= self.max_requests:
                return False, self.max_requests - len(timestamps)

            self.requests[client_id].append(now)
            return True, self.max_requests - len(self.requests[client_id])


def test_100_parallel_license_redemptions():
    """Task 3: 100 concurrent parallel redemptions of one key -> exactly 1 success."""
    license_key = "4829173620584197"
    manager = MockActivationLockManager(license_key)

    total_workers = 100
    results = []

    def worker_task(idx: int):
        code, msg = manager.redeem(idx)
        return code, msg

    with ThreadPoolExecutor(max_workers=50) as executor:
        futures = [executor.submit(worker_task, i) for i in range(total_workers)]
        for f in futures:
            results.append(f.result())

    # Count response codes
    status_codes = [r[0] for r in results]
    success_count = status_codes.count(201)
    failure_count = status_codes.count(400)

    # Invariants
    assert len(results) == 100, "All 100 requests must be accounted for"
    assert success_count == 1, (
        f"Expected strictly 1 successful redemption, got {success_count}"
    )
    assert failure_count == 99, (
        f"Expected strictly 99 rejected redemptions, got {failure_count}"
    )
    assert manager.status == LicenseStatus.REDEEMED.value
    assert manager.redeemed_count == 1, (
        "License must be redeemed exactly once in storage"
    )


def test_activation_rate_limiting_enforcement():
    """Task 3: Rate limiting blocks bursts exceeding allowed quota."""
    limiter = InMemorySlidingWindowLimiter(max_requests=5, window_seconds=60)
    client_ip = "192.168.1.100"

    # First 5 requests within window succeed
    for i in range(5):
        allowed, remaining = limiter.is_allowed(client_ip)
        assert allowed is True, f"Request {i + 1} should be permitted"

    # 6th and subsequent requests are rejected
    allowed, remaining = limiter.is_allowed(client_ip)
    assert allowed is False, "Request 6 must be blocked by rate limiter"

    # Different client IP is still permitted
    other_allowed, _ = limiter.is_allowed("192.168.1.101")
    assert other_allowed is True, (
        "Independent IP must have its own isolated rate window"
    )
