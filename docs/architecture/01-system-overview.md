# 01 — System Overview (C4: Context & Containers)

*Verified against source 2026-07-04 (branch `sprint-3-hitl-tiering`).*

ClearAuth (working repo name: PaxOS demo) is a prior-authorization lifecycle
platform: it ingests denial letters, checks payer PA criteria, and generates
cited, gatekept appeal letters with a human reviewer in the loop. The repo
holds two things at once: a **polished demo UI** (scenario-driven, runs fully
offline) and a **real backend build** (FastAPI + a LangGraph generation
pipeline with confidence-tiered HITL routing and a durable exception hold
in the case store). See [ADR-0005](adr/0005-dual-branch-strategy.md) for why.

## Level 1 — System context

```mermaid
flowchart TB
    reviewer["Clinical ops reviewer<br/>(Operate role)"]
    builder["Platform engineer<br/>(Build role)"]

    subgraph clearauth ["ClearAuth"]
        ui["Demo UI<br/>(React SPA)"]
        api["Appeal generation API<br/>(FastAPI backend)"]
    end

    groq["Remote LLM provider<br/>(target: none wired today)"]
    payer["Payer rails<br/>(PAS / appeal channels)"]
    ehr["EHR systems<br/>(Epic, Athena, ModMed)"]
    langfuse["Langfuse<br/>(tracing / evals)"]

    reviewer --> ui
    builder --> ui
    ui -- "POST /api/appeal/generate (SSE)" --> api
    api -.->|"target: timeout, bounded retry,<br/>circuit breaker"| groq
    api -.->|target| payer
    api -.->|target| ehr
    api -.->|target| langfuse

    style payer stroke-dasharray: 5 5
    style ehr stroke-dasharray: 5 5
    style langfuse stroke-dasharray: 5 5
```

Dashed = **target** (not yet integrated). The only live external dependency
today is none: the only implemented backend is `LLM_BACKEND=mock`, which
makes zero network calls (Groq was removed in T-52)
([backend/ml/mock_backend.py](../../backend/ml/mock_backend.py)).

**Trust notes:** denial letters and any payer/EHR content are untrusted input
(see [07-security-architecture.md](07-security-architecture.md)). LLM output
is also untrusted until it passes the deterministic gatekeeper
([ADR-0003](adr/0003-deterministic-gatekeeper.md)).

## Level 2 — Containers

```mermaid
flowchart TB

    subgraph frontend["React SPA — src/ (Vite + Tailwind, TS strict)"]
        views["Role views: Operate / Build / Scale / Sponsor<br>src/components/"]
        portfolio["Case-queue workspace (3-pane)<br>src/components/portfolio/"]
        poc["POC live-pipeline view<br>src/components/poc/"]
        scenarios["Scenario fixtures (offline demo data)<br>src/data/scenarios.tsx"]
    end

    subgraph backend["FastAPI backend — backend/"]
        main["main.py<br>auth middleware • LLM factory • SSE routes"]
        orchestrator["agents/graph.py<br>appeal LangGraph StateGraph<br>stateless per request (ADR-0025)"]
        pa_orch["agents/initial_pa_graph.py<br>initial-PA StateGraph (no LLM)"]
        nodes["agents/nodes<br>ingestion • retrieval • synthesis • gatekeeper<br>tier_router • finalize<br>crd_check • pa_assembly • pas_submit • determination"]
        ml["ml<br>LLMBackend Protocol • mock"]
        audit["audit/<br>boundary • store • correlation IDs<br>writes AuditRecord before terminal event — ADR-0009"]
        etl["etl<br>denial_letter → AppealRequest • pas_rail (X12-278)"]
        sec["security<br>sanitize • redact_phi"]
        evals["evals<br>structural scorer • fixtures adapter"]
    end

    subgraph data["Case storage and reference data"]
        pareq["data/pa_requirements.json"]
        golden["golden/<br>evals/fixtures/scenarios.json"]
        qdrant["Qdrant vector store"]
        pg["PostgreSQL case store and immutable letter versions"]
    end

    groq2["Remote LLM provider (target)"]

    poc -->|SSE| main
    views --> scenarios
    portfolio --> scenarios
    main --> orchestrator
    main --> pa_orch
    orchestrator -->|persist exception hold| pg
    main -->|resume and list pending reviews| pg
    orchestrator --> nodes
    pa_orch --> nodes
    orchestrator --> ml
    orchestrator --> evals
    orchestrator --> audit
    pa_orch --> audit
    ml -.-> groq2
    etl --> sec
    nodes --> pareq
    evals --> golden
    audit -.->|target: durable rows| pg
    etl -.->|target: upload route| main
    qdrant -.-> nodes

    style qdrant stroke-dasharray:5 5
```

### Container responsibilities

| Container | Path | Responsibility | Today |
| --- | --- | --- | --- |
| Demo UI | `src/` | Role-based demo views; entirely scenario-fixture-driven; works with no backend | Live |
| Queue workspace | `src/components/portfolio/` | Three-pane case queue (case list · criteria/letter workspace · citation ground truth); pure queue/transition logic in `caseQueue.ts`, patient-context resolution in `src/data/patientContext.ts` | Live |
| POC view | `src/components/poc/` | The one UI surface that calls the real backend (SSE streaming appeal generation), with offline fallback | Live |
| API | `backend/main.py` | Session and bearer authentication, LLM backend factory and SSE routes for appeal generation, appeal review and initial PA submission | Live |
| Appeal pipeline | `backend/agents/graph.py`, `generate.py`, `resume.py` | LangGraph runs synthesis and gatekeeper retries within one request. Exception drafts require an authorized case and commit to PostgreSQL before the terminal event. Resume validates edits against the stored draft. | Live ([ADR-0025](adr/0025-human-holds-in-the-case-store.md)) |
| Initial-PA pipeline | `backend/agents/initial_pa_graph.py` | Second LangGraph `StateGraph` (over `InitialPaState`), **no LLM**: pa_ingestion → crd_check → [PA required?] → pa_assembly → pas_submit → determination⟲ → finalize; submits over the stub PAS rail (`etl/pas_rail/`, X12-278 shape) | Live |
| Audit boundary | `backend/audit/` | Single interception point (`boundary.with_audit`): stamps `correlation_id` and writes exactly one `AuditRecord` to the in-memory store **before** the terminal SSE event | Live (in-memory list; [ADR-0009](adr/0009-idempotency-key-and-audit-writes.md)) |
| LLM layer | `backend/ml/` | Provider-neutral `LLMBackend` Protocol; mock implementation; circuit breaker for remote providers | Live |
| ETL | `backend/etl/` | Adapters: `denial_letter/` (untrusted document → validated `AppealRequest`, not yet an HTTP route) and `pas_rail/` (canonical `PaSubmission` → X12-278, deterministic `submission_ref`) | Live as library |
| Security | `backend/security/` | Cross-cutting: text sanitization, hidden-PDF-text detection, PHI redaction | Live |
| Evals | `backend/evals/` | Deterministic structural scoring; golden-set fixture bridge | Live |
| Vector store / DB | — | Qdrant (policy retrieval), durable audit history (case-store review history is live) | Target ([10-roadmap-traceability.md](10-roadmap-traceability.md)) |

### The frontend/backend seam

The SPA is **not** a thin client over the backend. By design
([ADR-0005](adr/0005-dual-branch-strategy.md)):

- By default all views — including the POC — render from
  `src/data/scenarios.tsx` fixtures with **no network**; the static demo deploy
  has no backend.
- **Live mode is opt-in** (`VITE_API_BASE_URL` set at build/dev time). One
  switch point (`src/components/poc/live/liveMode.ts`) makes `App` render the
  live shell (`LiveApp`) instead of the simulated tree; the simulated
  components never branch on mode. Live mode logs in via the cookie/CSRF BFF
  and drives `POST /api/appeal/generate` / `/api/appeal/resume` and
  `GET /api/reviews/pending` over the SSE stream in
  [06-api-contract.md](06-api-contract.md). **No API key ships in the bundle.**
- Shared shapes are duplicated deliberately, with parity enforced by tests:
  `src/types.ts` ↔ `backend/models/schemas.py`
  (see [03-domain-model.md](03-domain-model.md)).

The typed client library at [src/lib/](../../src/lib/) — a POST-SSE `fetch`
reader plus route wrappers over the generated wire types, cookie/CSRF auth — is
consumed by the live shell in `src/components/poc/live/` (Sprint FI Slice 4).
See the *Client consumption* section of [06-api-contract.md](06-api-contract.md).

## Branches

| Branch | Purpose |
| --- | --- |
| `main` | The real build holding the latest live code (backend, frontend, CI gates). All feature branches target `main` ([ADR-0005](adr/0005-dual-branch-strategy.md), amended 2026-12-28). |
| `demo` | Presentation branch running the single product shell ([ADR-0016](adr/0016-single-shell-capability-manifest.md)) on fixtures (`app.yaml`, DigitalOcean static site); never makes live model calls by default. Syncs from `main` only on May's explicit presentation sync. |
| feature branches | TDD vertical slices; target `main` by pull request. |
