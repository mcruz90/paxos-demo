# 07 — Security Architecture: PHI Boundary & Threat Model

*Verified against source 2026-07-02 (branch `project-review-hardening`).
Companion docs: [/docs/backend-security-debt.md](../backend-security-debt.md)
(debt history), [/docs/golden-set-governance.md](../golden-set-governance.md)
(data classification), CLAUDE.md §Security Defaults + §Dependency Security
(the rules). This doc maps the controls to the architecture.*

## PHI boundary

PHI may live **inside** the process (requests, pipeline state, prompts sent
to the configured LLM provider). It must never leave via **side channels** —
logs, traces, error messages, fixtures.

```mermaid
flowchart LR
    subgraph inside ["Inside the boundary (PHI allowed)"]
        req["AppealRequest / PipelineState"]
        prompt["LLM prompt (XML-delimited)"]
        letter["Generated letter"]
    end

    subgraph sinks ["External sinks (PHI forbidden)"]
        logs["Server logs"]
        traces["Langfuse traces (target)"]
        client_err["SSE error messages"]
        golden["Golden set / fixtures"]
    end

    provider["LLM provider (none wired today)"]

    req --> prompt --> provider
    provider --> letter
    req -- "identifiers only<br/>(scenario_id, never text)" --> logs
    letter -- "redact_phi() required" --> traces
    req -- "generic message only" --> client_err
    golden -. "synthetic-by-construction<br/>(IDENTITY_POOL; CI-scanned)" .- req
```

Controls at each sink:

- **Logs:** pipeline logging records identifiers only (`scenario_id`) —
  never request or letter text. Any text that touched a denial letter or
  patient record must pass `redact_phi()`
  ([backend/security/redact.py](../../backend/security/redact.py)) first:
  deterministic regex scrub of SSN, MRN (`PH-\d+`), DOB, `First M. Last`
  (hard-7), and two-word Title-Case names. Known trade-off: over-redacts
  Title-Case prose ("Medical Director") — acceptable for logs; revisit
  before any Langfuse text processing.
- **SSE errors:** clients get generic messages; detail stays server-side
  (hard-2).
- **Golden set:** synthetic-by-construction — identities come only from the
  closed `IDENTITY_POOL`; `tests/unit/test_golden_compliance.py` scans for
  PHI-shaped content and fixture drift as a CI gate.
- **LLM provider:** sending the prompt to the configured provider is a
  deliberate, visible data flow (the `LLM_BACKEND` decision). `mock` keeps
  everything in-process.

## Visibility planes & the tokenization boundary (ADR-0014 — Accepted 2026-07-17)

The single PHI wall above is refined into **three visibility planes** —
data (Operate: rehydrated PHI, own patients only), control (Build/Scale:
PHI-free by construction), analytics (Sponsor: suppressed aggregates,
n ≥ 11) — with a **tokenization boundary at ETL ingest**: direct
identifiers (Safe Harbor classes) are replaced with typed tokens
(`{{PATIENT_NAME}}`, `{{DOB}}`, …) as the first operation on ingested text;
the pipeline, LLM, gatekeeper, evals, and audit all work on the tokenized
case; rehydration happens only at egress (Operate rendering, final letter
assembly). The persona × data-class matrix and the enforcement table live in
[12-phi-data-planes.md](12-phi-data-planes.md).

The 2026-07-17 amendment commits the **hybrid scrub**: (1) deterministic
typed tokenization (the reversible, testable guarantee), (2) a self-hosted
healthcare-NER **sidecar** as a detector for residual free-text identifiers
(hits masked/quarantined, never rehydrated; model chain isolated from the
backend tree), and (3) a deterministic **leak gate at the `LLMBackend`
seam** that blocks any outbound prompt containing a known identifier or an
unresolved NER hit. Honesty scope: the claim is "the LLM never receives
direct identifiers," never "the AI never sees PHI."

**Enforced today (pre-tokenizer):** the side-channel controls above,
unchanged. Tokenizer + leak gate land with P9a; the NER sidecar with P9b
(gated on model vetting + a de-identification eval). Until then this
section is target posture, per the enforcement table in doc 12.

## Untrusted-input defenses (documents)

Layered along ETL Flow 1 (diagram in [04-data-flow.md](04-data-flow.md)):

| Layer | Defense | Code |
| --- | --- | --- |
| Size/type | 5 MB cap; magic-byte detection (never filename); rejects `MZ`/`ELF`/`PK` outright | [pipeline.py](../../backend/etl/denial_letter/pipeline.py), [file_detector.py](../../backend/etl/denial_letter/file_detector.py) |
| Text hygiene | Null-byte strip; bidi overrides flagged + removed; zero-width chars removed; NFKD homoglyph normalization with low-ratio non-ASCII flagging | [sanitize.py](../../backend/security/sanitize.py) `sanitize_extracted_text` |
| Injection phrases | Pattern list ("ignore previous instructions", "reveal system prompt", …) — **always** scanned, even when an earlier check already flagged, so combined attacks surface fully (fixed in backend-security-debt) | same |
| Hidden PDF text | PhantomLint-style scan of the raw content stream for white-fill + text-draw operator pairs; an **unreadable page is itself flagged** (`confidence 0.5`, hard-6) — conservative direction, routes to human review | [sanitize.py](../../backend/security/sanitize.py) `ocr_consistency_check` |
| Enforcement | Any flag ⇒ `security_hold=True` on the `AppealRequest`; the pipeline gate terminates held requests before any node — the LLM is never invoked (hard-1) | [graph.py](../../backend/agents/graph.py) |
| Prompt containment | Untrusted text enters the prompt only inside `<pa_requirements>` / `<denial_letter>` XML slots — never raw interpolation | [prompts.py](../../backend/agents/prompts.py) |

**Enforcement-pairing rule** (from the hardening review): every detection
flag must have exactly one downstream enforcement point, with a test proving
the pair. Detection without enforcement is how hard-1 happened.

## LLM-output defenses

The other untrusted input is the model itself
([ADR-0003](adr/0003-deterministic-gatekeeper.md)): deterministic gatekeeper
before any downstream use (length, drug, diagnosis, refusal/AI-identity
phrases), structural eval scores on the `DoneEvent`, and the
no-uncited-claim rule (CLAUDE.md §AI Output Accountability) whose full
claim→citation enforcement is golden-set `claim_citation` scorer work.

## Threat table (STRIDE-lite, by boundary)

| Boundary | Threat | Mitigation today | Gap / planned |
| --- | --- | --- | --- |
| Uploaded document | Prompt injection (visible text) | Injection-phrase scan → security hold | Phrase list is enumerable; redteam fixtures (`*_redteam`) exercise it |
| Uploaded document | Hidden-text injection (white text, bidi, zero-width, homoglyphs) | PhantomLint + sanitizer + conservative unreadable-page flag | Confidence heuristic, not proof; human review is the backstop |
| Uploaded document | Malicious file (executable, zip bomb) | Magic-byte rejection + 5 MB cap before any parser runs | OOXML unsupported by policy (rejected as `PK`) |
| API | Auth bypass | Dual scheme on all `/api/*` (Bearer key OR httpOnly session cookie), middleware before body parse, `hmac.compare_digest` for both ([ADR-0013](adr/0013-fastapi-bff-session-cookie-auth.md)) | Rate limiting (`slowapi`) deferred until internet-facing; sessions single-worker pre-DB |
| API (browser) | Session-token theft via XSS | Session id is httpOnly + Secure + SameSite=Strict — unreachable from JS; the browser never holds the service Bearer key | Pre-DB in-memory session store shards across workers (Phase 3 shared store) |
| API (browser) | Cross-site request forgery | SameSite=Strict cookie + double-submit `X-CSRF-Token` on cookie-authenticated writes; CORS narrowed to a `CORS_ORIGINS` allowlist with `allow_credentials` (no `*`) | Bearer path is CSRF-exempt by design (no ambient cookie) |
| API (read paths) | Cross-tenant data access (one tenant reads another's audit/queue rows) | Fail-closed `TenancyScope` at the store query boundary: `all_records` requires a scope (no scope, no rows); a cookie session is scoped to its `tenant_id` claim, a Bearer/service caller is platform-plane ([ADR-0017](adr/0017-tenancy-patient-assignment.md)) | Single seeded tenant pre-DB; real multi-tenant isolation + panel scoping (O9) land with the Phase 3 durable store |
| LLM output | Uncited/hallucinated claims reaching a payer | Gatekeeper floor + structural scores + human review before submit | Claim→span faithfulness scorer (golden-set `claim_citation`) |
| LLM output | Refusal/identity leakage into a formal letter | `_REFUSAL_PATTERNS` gate + retry | Pattern list maintenance |
| Side channels | PHI in logs/traces/errors | Identifiers-only logging, `redact_phi`, generic client errors, golden-set CI scan | Langfuse re-vetting required before tracing lands ([ADR-0007](adr/0007-deferred-dependencies.md)) |
| Supply chain | Malicious/vulnerable package | CLAUDE.md pre-install protocol; `pip-audit` fails CI (one dated, ADR-backed ignore: [ADR-0028](adr/0028-pillow-imagemath-accepted-risk.md), Pillow ImageMath banned by ruff TID251); `npm audit`; pinned CVE floors (`urllib3>=2.7.0`); deferred-deps rule | Human vigilance on the protocol itself |
| External provider | Degraded/hostile dependency | 30s timeout, 2 bounded retries, circuit breaker (3 failures → 30s cooldown) | — |

## Standing invariants

1. A flagged document never reaches the LLM.
2. PHI never leaves via a side channel unredacted.
3. LLM output never reaches a payer-facing artifact without passing the
   deterministic gate and human review.
4. Every stream terminates with a typed event — failures are visible, never
   swallowed.
5. No package enters the tree without the pre-install protocol.
6. A tenant-scoped read never returns another tenant's rows — scoping is a
   required argument at the store query boundary, never an optional handler
   step (fail-closed, ADR-0017).

Any change that weakens one of these needs an ADR, not just a PR.

## Patient-case routes: durable panel enforcement

The local case API described in [06](06-api-contract.md#durable-patient-case-metadata-local-integration-increment)
implements the group panel boundary accepted in ADR-0017. Session tenant and
subject identify an explicitly provisioned active database principal; its actor
id is used for audit. Client bodies cannot supply claims or grants. All supported
tenant roles require a matching group membership and patient assignment. There
is no automatic login enrollment, Bearer wildcard, or break-glass path.

Authorization reads and case I/O share a transaction. Shared locks on the matched
principal, membership and patient assignment prevent revocation from committing
mid-operation; subsequent requests reload authorization. Missing grants and cases
are indistinguishable 404 responses. Every write needs cookie CSRF and the outer
commit must succeed before HTTP success. Failures return fixed metadata codes.

This is isolated synthetic infrastructure on the existing in-memory session
provider. It does not harden the legacy generation/resume paths, implement an IdP,
provision application accounts, introduce production database roles, or make the
administrative local database tamper-proof. Those boundaries remain separate work.
