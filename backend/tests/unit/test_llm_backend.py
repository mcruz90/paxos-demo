"""Tests for the provider-neutral LLM backend seam (ml/llm_backend.py).

The provider is deliberately NOT decided — the Protocol is the contract the
pipeline codes against, and each provider (mock today, future ollama/openai/
anthropic) is one interchangeable implementation file behind it. Swapping or
adding a provider must never touch agents/ (CLAUDE.md Strategy-pattern rule).

Resilience requirements (CLAUDE.md "External APIs can be down"): explicit
timeout, bounded retries, and a short-circuit after repeated failures.
"""

from __future__ import annotations

import pytest

from errors import LLMUnavailableError
from ml.llm_backend import CircuitBreaker, LLMBackend
from ml.mock_backend import MockLLMBackend

# ---------------------------------------------------------------------------
# Protocol conformance
# ---------------------------------------------------------------------------


def test_mock_backend_satisfies_llm_backend_protocol() -> None:
    assert isinstance(MockLLMBackend(), LLMBackend)


# ---------------------------------------------------------------------------
# Circuit breaker — short-circuit after repeated failures
# ---------------------------------------------------------------------------


class _FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_breaker_opens_after_threshold_failures() -> None:
    clock = _FakeClock()
    breaker = CircuitBreaker(failure_threshold=3, cooldown_seconds=30.0, clock=clock)

    for _ in range(3):
        breaker.check()
        breaker.record_failure()

    with pytest.raises(LLMUnavailableError):
        breaker.check()


def test_breaker_closes_again_after_cooldown() -> None:
    clock = _FakeClock()
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=30.0, clock=clock)

    breaker.record_failure()
    breaker.record_failure()
    with pytest.raises(LLMUnavailableError):
        breaker.check()

    clock.now = 31.0
    breaker.check()  # must not raise after cooldown


def test_breaker_success_resets_failure_count() -> None:
    clock = _FakeClock()
    breaker = CircuitBreaker(failure_threshold=2, cooldown_seconds=30.0, clock=clock)

    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.check()  # 1 consecutive failure < threshold — must not raise


# ---------------------------------------------------------------------------
# Factory — provider selected by env var; no implicit provider commitment
# ---------------------------------------------------------------------------


def test_factory_returns_mock_backend(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BACKEND", "mock")
    from main import _build_llm_backend

    assert isinstance(_build_llm_backend(), MockLLMBackend)


def test_factory_rejects_unknown_backend(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BACKEND", "notaprovider")
    from main import _build_llm_backend

    with pytest.raises(ValueError, match="notaprovider"):
        _build_llm_backend()


def test_factory_requires_explicit_backend_selection(monkeypatch) -> None:
    """No silent default provider — the provider decision is deliberately open,
    so an unset LLM_BACKEND must fail fast with the available options."""
    monkeypatch.delenv("LLM_BACKEND", raising=False)
    from main import _build_llm_backend

    with pytest.raises(ValueError, match="LLM_BACKEND"):
        _build_llm_backend()


def test_factory_no_longer_offers_groq(monkeypatch) -> None:
    """Groq was removed (flow board T-52): it was unused, and a provider nobody
    runs is supply-chain surface with no benefit. LLM_BACKEND=groq must now fail
    like any unknown provider, and the error must not advertise it."""
    monkeypatch.setenv("LLM_BACKEND", "groq")
    from main import _AVAILABLE_BACKENDS, _build_llm_backend

    assert "groq" not in _AVAILABLE_BACKENDS
    with pytest.raises(ValueError, match="Unknown LLM_BACKEND"):
        _build_llm_backend()
