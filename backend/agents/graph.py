"""Stateless appeal generation graph with deterministic gate and human-review routing."""

from __future__ import annotations

import hashlib
import logging
from asyncio import to_thread

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from agents.nodes.gatekeeper import MAX_RETRIES, run_gatekeeper
from agents.nodes.ingestion import run_ingestion
from agents.nodes.retrieval import run_retrieval
from agents.nodes.synthesis import apply_synthesis, build_prompt
from agents.nodes.tier_router import run_tier_router
from evals.appeal_evals import eval_structural
from models.schemas import (
    CaseTier,
    ChunkEvent,
    DoneEvent,
    ErrorEvent,
    PipelineState,
    StepEvent,
)
from storage.appeal_review_repository import ReviewError
from storage.case_authorization import CaseAccessDenied

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Graph nodes — thin wrappers around the pure node functions in agents/nodes/.
# Wrappers own event emission (via the custom stream writer) and nothing else;
# all pipeline logic stays in the node modules. Node functions are resolved as
# module globals at call time, not captured at graph build time, so tests can
# monkeypatch them on this module.
# ---------------------------------------------------------------------------


async def _ingestion_node(state: PipelineState) -> PipelineState:
    writer = get_stream_writer()
    writer(StepEvent(step="ingestion", label="Validating request…"))
    return run_ingestion(state["request"])


async def _retrieval_node(state: PipelineState) -> PipelineState:
    writer = get_stream_writer()
    writer(StepEvent(step="retrieval", label="Retrieving PA requirements…"))
    updated = run_retrieval(state)
    if policy_hold := updated.get("policy_hold"):
        writer(ErrorEvent(message=policy_hold))
    return updated


async def _synthesis_node(state: PipelineState, config: RunnableConfig) -> PipelineState:
    writer = get_stream_writer()
    writer(StepEvent(step="synthesis", label="Generating appeal letter…"))

    llm_backend = config["configurable"]["llm_backend"]

    # Stream tokens while also collecting the full text
    prompt = build_prompt(state)
    collected: list[str] = []
    async for chunk in llm_backend.generate_stream(prompt):
        collected.append(chunk)
        writer(ChunkEvent(text=chunk))

    return apply_synthesis(state, "".join(collected), llm_backend.model_name)


async def _gatekeeper_node(state: PipelineState) -> PipelineState:
    state = run_gatekeeper(state)
    if not state["passed_gatekeeper"]:
        state = {**state, "retry_count": state["retry_count"] + 1}
    return state


async def _tier_router_node(state: PipelineState) -> PipelineState:
    # Deterministic HITL routing on the gatekeeper-pass path (S3 Slice 3) —
    # never an LLM deciding tier (Illinois, MD HB 1563). Runs before finalize
    # so the DoneEvent can surface the review tier.
    writer = get_stream_writer()
    writer(StepEvent(step="tier_router", label="Assigning review tier…"))
    return run_tier_router(state)


def _build_done_event(state: PipelineState) -> DoneEvent:
    """Build the terminal DoneEvent from the current appeal text — shared by
    the primary finalize path and the resume path (S3 Slice 4b), so the
    outbound artifact is scored and hashed the same way whether it is the
    machine draft or a human-edited version."""
    full_text = state["appeal_text"]

    # Structural evaluation scores (deterministic, no LLM)
    try:
        scores = eval_structural(full_text, state["request"])  # type: ignore[arg-type]
    except Exception as e:
        logger.warning("eval_structural failed: %s", e)
        scores = {}

    ref = hashlib.sha256(full_text.encode()).hexdigest()[:12]
    return DoneEvent(
        resume_gate=state.get("resume_gate"),
        model=state["model_name"],
        ref=ref,
        structural_scores=scores,
        pa_resolution=state["pa_resolution"],
        retry_count=state["retry_count"],
        tier=state["tier"],
    )


async def _finalize_node(state: PipelineState, config: RunnableConfig) -> PipelineState:
    writer = get_stream_writer()
    binding = config["configurable"].get("review_context")
    if state["tier"] == CaseTier.exception:
        if binding is None:
            writer(ErrorEvent(message="An authorized case is required for exception review."))
            return state
        try:
            state = await to_thread(binding.service.park, binding, state)
        except (ReviewError, CaseAccessDenied) as exc:
            writer(ErrorEvent(message=str(exc)))
            return state
    done = _build_done_event(state)
    if state["tier"] != CaseTier.exception and state["request"].replaces_attempt is not None:
        if binding is None:
            writer(ErrorEvent(message="case_not_found"))
            return state
        try:
            done.pending_target_attempt = await to_thread(
                binding.service.pending_target, binding, state["request"]
            )
        except (ReviewError, CaseAccessDenied) as exc:
            writer(ErrorEvent(message=str(exc)))
            return state
    writer(done)
    return state


async def _exhausted_node(state: PipelineState) -> PipelineState:
    writer = get_stream_writer()
    writer(
        ErrorEvent(
            message=(
                "Appeal generation failed after "
                f"{MAX_RETRIES} attempts. "
                + (state["errors"][-1] if state.get("errors") else "Quality checks did not pass.")
            ),
            retry_count=MAX_RETRIES,
        )
    )
    return state


def _after_gatekeeper(state: PipelineState) -> str:
    """Conditional edge: pass → tier_router; fail → retry synthesis or give up.

    On a pass the run first goes through tier_router (deterministic HITL
    routing) and only then to finalize. The exhausted branch produced no
    acceptable letter, so it never routes a tier — it terminates as an error.
    (tier_router only ever sees retry_count ≤ MAX_RETRIES-1: the exhausted
    branch intercepts >= MAX_RETRIES first, so decide_tier's
    gatekeeper-exhausted → exception rule is unreachable from this path and
    stays a defensive completeness guarantee, exercised in unit tests.)
    """
    if state["passed_gatekeeper"]:
        return "tier_router"
    if state["retry_count"] < MAX_RETRIES:
        return "synthesis"
    return "exhausted"


def _build_graph() -> StateGraph:
    graph: StateGraph = StateGraph(PipelineState)
    graph.add_node("ingestion", _ingestion_node)
    graph.add_node("retrieval", _retrieval_node)
    graph.add_node("synthesis", _synthesis_node)
    graph.add_node("gatekeeper", _gatekeeper_node)
    graph.add_node("tier_router", _tier_router_node)
    graph.add_node("finalize", _finalize_node)
    graph.add_node("exhausted", _exhausted_node)

    graph.add_edge(START, "ingestion")
    graph.add_edge("ingestion", "retrieval")
    graph.add_conditional_edges(
        "retrieval",
        lambda state: END if state.get("policy_hold") else "synthesis",
        {END: END, "synthesis": "synthesis"},
    )
    graph.add_edge("synthesis", "gatekeeper")
    graph.add_conditional_edges(
        "gatekeeper",
        _after_gatekeeper,
        {"tier_router": "tier_router", "synthesis": "synthesis", "exhausted": "exhausted"},
    )
    graph.add_edge("tier_router", "finalize")
    graph.add_edge("finalize", END)
    graph.add_edge("exhausted", END)
    return graph


_PIPELINE = _build_graph().compile()
