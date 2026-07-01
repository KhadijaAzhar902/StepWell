"""The token bucket, with a clock the test controls."""

import uuid

from stepwell.api.rate_limit import RateLimit


def test_a_burst_is_allowed_then_a_steady_rate() -> None:
    limit, busy, quiet = RateLimit(per_second=10, burst=5), uuid.uuid7(), uuid.uuid7()
    assert [limit.allows(busy, 0.0) for _ in range(6)] == [True] * 5 + [False]
    assert limit.allows(quiet, 0.0), "other teams are not affected"
    assert limit.allows(busy, 0.11)
    assert not limit.allows(busy, 0.12)
    assert [limit.allows(busy, 60.0) for _ in range(6)] == [True] * 5 + [False]
