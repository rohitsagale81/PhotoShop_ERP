"""Shared pytest isolation hooks (resets in-memory rate-limit windows per test)."""

from __future__ import annotations

import pytest

from app.core.rate_limiter import rate_limiter


@pytest.fixture(autouse=True)
def _reset_rate_limiter_per_test():
    rate_limiter.reset()
    yield
    rate_limiter.reset()
