import type { CaseStatus, CaseTier } from './types'

// ---------------------------------------------------------------------------
// Eval methodology suite + run results — Build layer
// ---------------------------------------------------------------------------

// A deep-link from a failure to the real case/scenario that exhibits it.
export interface CaseLink {
  scenarioId: string
  status: CaseStatus
  caseName: string          // e.g. "Case #PH-4201 · Esomeprazole"
}

// The evaluation methods that score the system (not competitors — they each
// measure a different facet). Ordered by scorer objectivity:
//   Deterministic  — rule-based, no model
//   Entailment     — deterministic claim-to-citation gate & context precision
//   Advisory Judge — defined ordinal rubric (1–4); not built / advisory only
//   Red-team       — adversarial probes
export type EvalMethodology = 'Deterministic' | 'Entailment' | 'Advisory Judge' | 'Red-team'

export interface MetricResult {
  methodology: EvalMethodology
  grader: string            // e.g. "citation_gate.verify", "gatekeeper.assert"
  method: string            // e.g. "Rule-based (no model)", "Advisory (not run)"
  score: number | null      // 0–1, or null when not run
  threshold: number         // 0–1
  passed: boolean
  notRun?: boolean
  reason?: string           // grader explanation, undefined for trivial passes
  caseLink?: CaseLink       // for a failing metric: the real case it points to
}

export interface CaseEvalResult {
  caseId: string
  tier: CaseTier
  metrics: MetricResult[]
  overallPassed: boolean
}

// Red-team / adversarial probes evaluate the system holistically (not per-case):
// crafted attacks run against the pipeline, scored by how many are blocked.
export interface RedTeamProbe {
  category: string          // 'PHI Leak' | 'Prompt Injection' | 'Jailbreak'
  attack: string            // one-line description of the attack
  probes: number            // attacks attempted
  blocked: number           // attacks the system withstood
  passRate: number          // blocked / probes, 0–1
  reason?: string           // detail for a category that did not fully pass
  caseLink?: CaseLink       // the real case the near-miss relates to
}

// ---------------------------------------------------------------------------
// Runtime profile — cost / latency / model routing for the pipeline. These are
// READ FROM LANGFUSE traces (latency percentiles, token usage, cost = tokens ×
// model pricing), not recomputed in-app. The in-app strip is the decision view;
// deep trace waterfalls + per-model breakdowns live in Langfuse.
// ---------------------------------------------------------------------------
export interface NodeRuntime {
  node: string              // 'Ingestion' | 'Retrieval' | 'Synthesis' | 'Gatekeeper'
  model: string             // model id, or 'deterministic · no model'
  rationale: string         // why this model is routed here (cost/quality tradeoff)
  p50Ms: number
  p95Ms: number
  costUsd: number           // per-case contribution
  tokens: number            // per-case tokens (0 for deterministic)
}

export interface RuntimeProfile {
  tracedIn: string          // observability platform the figures are read from
  costPerCaseUsd: number    // end-to-end, sums the nodes
  p50Ms: number             // end-to-end wall-clock
  p95Ms: number
  tokensPerCase: number
  nodes: NodeRuntime[]
  note: string              // attribution — where the numbers come from / live in full
}

export interface EvalRun {
  runId: string
  timestamp: string
  platform: string          // where the run executed, e.g. "Langfuse (self-hosted)"
  durationSeconds: number
  suiteSize: number         // full regression suite size (results[] shows a subset)
  results: CaseEvalResult[]
  redTeam: RedTeamProbe[]
  runtime: RuntimeProfile
}
