"""A limit on requests per team, so that one team cannot slow down the others."""

import time
import uuid


class RateLimit:
    """A token bucket per team, held in memory by each server."""

    def __init__(self, per_second: float, burst: float) -> None:
        self._rate, self._burst = per_second, burst
        self._buckets: dict[uuid.UUID, tuple[float, float]] = {}

    def allows(self, team_id: uuid.UUID, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        left, since = self._buckets.get(team_id, (self._burst, now))
        left = min(self._burst, left + (now - since) * self._rate)
        allowed = left >= 1
        self._buckets[team_id] = (left - allowed, now)
        if len(self._buckets) > 10_000:
            self._forget_idle(now)
        return allowed

    def _forget_idle(self, now: float) -> None:
        full = self._burst / self._rate
        self._buckets = {k: v for k, v in self._buckets.items() if now - v[1] < full}
