"""Integration tests — full 4-node LangGraph DAG with MockLLMBackend.

No real LLM is called. Verifies the full pipeline produces the expected
SSE event sequence and that the gatekeeper accepts MOCK_APPEAL_TEXT.
"""

from __future__ import annotations

import pytest

from agents.generate import run_pipeline
from audit.store import AuditStore
from models.schemas import AppealRequest, CaseTier, DoneEvent, ErrorEvent, StepEvent
from tests.conftest import MockLLMBackend


def _run(request, llm_backend):
    return run_pipeline(request, llm_backend=llm_backend, audit_store=AuditStore())


@pytest.mark.asyncio
async def test_full_pipeline_emits_done_event(base_appeal_request: AppealRequest) -> None:
    """A valid request through the full DAG should emit a DoneEvent (not ErrorEvent)."""
    events = []
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        events.append(event)

    event_types = [e.event for e in events]
    assert "done" in event_types, f"Expected 'done' in {event_types}"
    assert "error" not in event_types, f"Unexpected 'error' in {event_types}"


@pytest.mark.asyncio
async def test_pipeline_step_sequence(base_appeal_request: AppealRequest) -> None:
    """Steps must appear in order: ingestion → retrieval → synthesis before done."""
    events = []
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        events.append(event)

    step_events = [e for e in events if isinstance(e, StepEvent)]
    step_names = [e.step for e in step_events]

    assert "ingestion" in step_names
    assert "retrieval" in step_names
    assert "synthesis" in step_names

    assert step_names.index("ingestion") < step_names.index("retrieval")
    assert step_names.index("retrieval") < step_names.index("synthesis")


@pytest.mark.asyncio
async def test_pipeline_emits_at_least_one_chunk(base_appeal_request: AppealRequest) -> None:
    """At least one ChunkEvent with non-empty text must be emitted during synthesis."""
    from models.schemas import ChunkEvent

    chunks = []
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        if isinstance(event, ChunkEvent):
            chunks.append(event)

    assert len(chunks) >= 1
    assert all(c.text for c in chunks)


@pytest.mark.asyncio
async def test_done_event_contains_model_name(base_appeal_request: AppealRequest) -> None:
    """DoneEvent must carry the model_name set by the synthesis node."""
    done = None
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        if isinstance(event, DoneEvent):
            done = event
    assert done is not None
    assert done.model == MockLLMBackend.model_name


@pytest.mark.asyncio
async def test_done_event_contains_structural_scores(base_appeal_request: AppealRequest) -> None:
    """DoneEvent.structural_scores must contain the expected eval dimensions."""
    done = None
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        if isinstance(event, DoneEvent):
            done = event
    assert done is not None
    expected_keys = {"drug_name_present", "diagnosis_present", "min_length"}
    assert expected_keys.issubset(done.structural_scores.keys())


@pytest.mark.asyncio
async def test_done_event_reports_pa_resolution(base_appeal_request: AppealRequest) -> None:
    """DoneEvent must surface which retrieval resolution path fired so the
    audit trail can distinguish a payer-specific letter from a generic-fallback
    letter (project-review-hardening item 5)."""
    done = None
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        if isinstance(event, DoneEvent):
            done = event
    assert done is not None
    assert done.pa_resolution == "plan_id"


@pytest.mark.asyncio
async def test_done_event_carries_tier(base_appeal_request: AppealRequest) -> None:
    """S3 Slice 3: the TierRouter runs on the gatekeeper-pass path, so the
    DoneEvent surfaces the deterministic HITL review tier. The golden Ozempic
    request has two mid-band criteria (0.92, 0.74), so it routes to complex —
    a non-trivial tier that proves the node is actually wired, not defaulted."""
    done = None
    async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
        if isinstance(event, DoneEvent):
            done = event
    assert done is not None
    assert done.tier == CaseTier.complex


@pytest.mark.asyncio
async def test_exhausted_error_run_has_no_tier(
    base_appeal_request: AppealRequest,
) -> None:
    """The exhausted path terminates as an ErrorEvent and never finalizes: no
    letter was produced, so there is nothing to route to a review surface.
    ErrorEvent carries no tier — tier is a property of a produced artifact."""

    class AlwaysFailBackend:
        model_name = "always-fail"

        async def generate_stream(self, prompt):
            yield "I cannot assist with this request."

        async def generate(self, prompt):
            return "I cannot assist with this request."

    events = []
    async for event in _run(base_appeal_request, llm_backend=AlwaysFailBackend()):
        events.append(event)

    error = next(e for e in events if isinstance(e, ErrorEvent))
    assert not hasattr(error, "tier"), "ErrorEvent must not carry a review tier"


@pytest.mark.asyncio
async def test_gatekeeper_retry_emits_error_after_max_retries(
    base_appeal_request: AppealRequest,
) -> None:
    """When MockLLMBackend always returns text that fails the gatekeeper, after 3 retries
    an ErrorEvent must be emitted."""

    class AlwaysFailBackend:
        model_name = "always-fail"

        async def generate_stream(self, prompt):
            yield "I cannot assist with this request."

        async def generate(self, prompt):
            return "I cannot assist with this request."

    events = []
    async for event in _run(base_appeal_request, llm_backend=AlwaysFailBackend()):
        events.append(event)

    event_types = [e.event for e in events]
    assert "error" in event_types
    assert "done" not in event_types

    error_event = next(e for e in events if isinstance(e, ErrorEvent))
    assert error_event.retry_count == 3


@pytest.mark.asyncio
async def test_security_hold_request_never_reaches_llm(
    base_appeal_request: AppealRequest,
) -> None:
    """A request carrying security_hold=True (set by the ETL when injection /
    hidden content is detected) must terminate with an ErrorEvent BEFORE any
    LLM call — detection without enforcement is not a security hold
    (project-review-hardening item 1)."""

    class SpyBackend:
        model_name = "spy"

        def __init__(self) -> None:
            self.called = False

        async def generate_stream(self, prompt):
            self.called = True
            yield "should never be emitted"

        async def generate(self, prompt):
            self.called = True
            return "should never be emitted"

    held = base_appeal_request.model_copy(
        update={
            "security_hold": True,
            "security_reason": "injection pattern detected: ignore\\s+previous",
        }
    )
    spy = SpyBackend()

    events = []
    async for event in _run(held, llm_backend=spy):
        events.append(event)

    event_types = [e.event for e in events]
    assert "error" in event_types, f"Expected 'error' in {event_types}"
    assert "done" not in event_types
    assert "chunk" not in event_types, "No LLM output may be streamed for a held request"
    assert spy.called is False, "LLM backend must never be invoked for a held request"

    error_event = next(e for e in events if isinstance(e, ErrorEvent))
    assert "security hold" in error_event.message.lower()


@pytest.mark.asyncio
async def test_production_mock_backend_passes_gatekeeper_for_any_scenario() -> None:
    """The production mock (ml/mock_backend.py, LLM_BACKEND=mock) must produce a
    letter that passes the gatekeeper for ANY golden scenario, not just Ozempic.
    A scenario-blind mock fails the gatekeeper's drug/diagnosis checks 3× and
    errors for every non-Ozempic case — Sprint 2 initial-PA scenarios would trip
    this immediately (project-review-hardening item 4)."""
    from evals.fixtures.schema import load_scenarios_fixture
    from evals.fixtures_adapter import eval_scenario_to_appeal_request
    from ml.mock_backend import MockLLMBackend as ProductionMock

    fixture = load_scenarios_fixture()
    livdelzi = next(
        s for s in fixture.scenarios if s.scenario_id == "livdelzi_cigna_hepatology_clinical_pa"
    )
    request = eval_scenario_to_appeal_request(livdelzi)

    events = []
    async for event in _run(request, llm_backend=ProductionMock()):
        events.append(event)

    event_types = [e.event for e in events]
    assert "done" in event_types, (
        f"Production mock must pass the gatekeeper for {request.drug!r}; got {event_types}"
    )
    assert "error" not in event_types


@pytest.mark.asyncio
async def test_node_exception_terminates_stream_with_error_event(
    base_appeal_request: AppealRequest, monkeypatch, caplog
) -> None:
    """SSE headers are sent before the pipeline runs, so a node exception must
    surface as a terminal ErrorEvent — never propagate out of the generator
    (which drops the connection with no event at all). Detail stays in the
    server log; the client gets a generic message
    (project-review-hardening item 2)."""
    import agents.graph as graph_module

    def _boom(state):
        raise RuntimeError("simulated node failure: internal detail")

    monkeypatch.setattr(graph_module, "run_retrieval", _boom)

    events = []
    with caplog.at_level("ERROR"):
        async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
            events.append(event)

    assert events, "Stream must emit events, not die silently"
    assert events[-1].event == "error", (
        f"Stream must terminate with 'error', got {events[-1].event}"
    )
    assert "done" not in [e.event for e in events]

    error_event = next(e for e in events if isinstance(e, ErrorEvent))
    assert "internal detail" not in error_event.message, (
        "Exception internals must not leak to the client"
    )
    assert any("pipeline" in r.message.lower() for r in caplog.records), (
        "Failure must be logged server-side"
    )


@pytest.mark.asyncio
async def test_eval_structural_failure_is_logged_not_silently_swallowed(
    base_appeal_request: AppealRequest, monkeypatch, caplog
) -> None:
    """A bug in eval_structural (e.g. AttributeError from a schema change) must be
    logged, not silently swallowed into an empty structural_scores dict that's
    indistinguishable from a genuine zero score (backend-security-debt item 5)."""
    import agents.graph as graph_module

    def _boom(full_text, request):
        raise AttributeError("simulated eval_structural bug")

    monkeypatch.setattr(graph_module, "eval_structural", _boom)

    done = None
    with caplog.at_level("WARNING"):
        async for event in _run(base_appeal_request, llm_backend=MockLLMBackend()):
            if isinstance(event, DoneEvent):
                done = event

    assert done is not None
    assert done.structural_scores == {}
    assert any("eval_structural" in record.message for record in caplog.records), (
        "Expected a warning log mentioning eval_structural failure"
    )
