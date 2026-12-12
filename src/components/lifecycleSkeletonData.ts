import { ARTIFACT_ACTOR, diffList, type VersionEntry } from './versioning'

// The full PA lifecycle, as a stage graph. Replaces the appeals-only "Appeal
// Skeleton": a case now runs order → coverage discovery → documentation →
// assembly → gatekeeper → submission → determination, with appeals as one branch.
// Each stage carries entry GATES (preconditions that must hold to advance), the
// SCHEMA it produces/consumes, and an optional artifact. Editable + versioned —
// every change rides the sandbox → eval-gate → staged-rollout path before prod.

export interface LifecycleStage {
  key: string
  name: string
  node: string          // pipeline node: Intake | Retrieval | Synthesis | Gatekeeper | Transmit | Determination | Routing
  role: string
  gates: string[]       // entry preconditions — all must hold to advance
  fields: { name: string; type: string }[]
  artifact?: string     // artifact this stage produces, if any
  branch?: string       // branch annotation (e.g. determination outcomes)
  loopsTo?: string      // stage this loops back to (e.g. appeal → assembly)
}
export interface LifecycleSkeletonData { stages: LifecycleStage[] }

export const NODES = ['Intake', 'Retrieval', 'Synthesis', 'Gatekeeper', 'Transmit', 'Determination', 'Routing']

// Display-only grouping of stages into lifecycle phases (not part of the
// versioned schema — keeps the read-mode diagram hierarchical without touching
// the editable data). Stages not listed fall back to their own group.
export const PHASE_BY_KEY: Record<string, string> = {
  intake: 'Establish need',      coverage: 'Establish need',
  documentation: 'Build the case', assembly: 'Build the case',
  gatekeeper: 'Validate & submit', submission: 'Validate & submit',
  determination: 'Resolve',       appeal: 'Resolve',
}

export const NODE_CLS: Record<string, string> = {
  Intake:        'text-slate-300 bg-slate-700/40 border-slate-600/40',
  Retrieval:     'text-sky-300 bg-sky-500/10 border-sky-500/20',
  Synthesis:     'text-violet-300 bg-violet-500/10 border-violet-500/20',
  Gatekeeper:    'text-emerald-300 bg-emerald-500/10 border-emerald-500/20',
  Transmit:      'text-blue-300 bg-blue-500/10 border-blue-500/20',
  Determination: 'text-amber-300 bg-amber-500/10 border-amber-500/20',
  Routing:       'text-red-300 bg-red-500/10 border-red-500/20',
}

export const LIFECYCLE_SKELETON_V1: LifecycleSkeletonData = {
  stages: [
    {
      key: 'intake', name: 'Order Intake', node: 'Intake',
      role: 'A new order/Rx — or an inbound payer denial, for the appeal path — arrives from the connected record. The trigger that opens a case.',
      gates: [],
      fields: [
        { name: 'order', type: 'NDC | HCPCS' },
        { name: 'patient / plan / member', type: 'str' },
        { name: 'source', type: 'Literal["ehr_fhir","crm","fax"]' },
        { name: 'inbound_denial?', type: 'DenialEvent | None' },
      ],
    },
    {
      key: 'coverage', name: 'Coverage Discovery', node: 'Retrieval',
      role: 'Da Vinci CRD — is a prior authorization required for this drug × plan, and which policy pack governs it? Resolves the pack on BIN/PCN/Group.',
      gates: ['A PA is required for this drug × plan — otherwise auto-approve and close'],
      fields: [
        { name: 'pa_required', type: 'bool | null' },
        { name: 'resolved_pack', type: 'PolicyPack' },
        { name: 'bin / pcn / group', type: 'str' },
        { name: 'effective_dates', type: 'DateRange' },
      ],
    },
    {
      key: 'documentation', name: 'Documentation', node: 'Retrieval',
      role: 'Da Vinci DTR — pull the payer-required documentation from the chart and auto-answer the questionnaire, binding every answer to a source.',
      gates: ['Every required criterion has supporting evidence — otherwise escalate to Exception'],
      fields: [
        { name: 'criterion_results[]', type: 'CriterionResult' },
        { name: 'questionnaire_answers[]', type: 'Answer' },
        { name: 'provenance', type: 'Citation' },
      ],
    },
    {
      key: 'assembly', name: 'Assembly', node: 'Synthesis',
      role: 'Assemble the structured PA request — or the appeal argument — from the criteria plus external supporting sources. Every claim is cited.',
      gates: [],
      artifact: 'prior_auth | appeal | counter_argument',
      fields: [
        { name: 'body', type: 'str' },
        { name: 'cited_claims[]', type: 'ClaimCitation' },
        { name: 'supporting_sources[]', type: 'Citation' },
      ],
    },
    {
      key: 'gatekeeper', name: 'Gatekeeper', node: 'Gatekeeper',
      role: 'Deterministic validation of the payload — no LLM. Drug/diagnosis present, every claim cited, payload well-formed.',
      gates: ['All deterministic checks pass — otherwise retry, then escalate to Exception'],
      fields: [
        { name: 'checks[]', type: 'GateCheck' },
        { name: 'passed', type: 'bool' },
      ],
    },
    {
      key: 'submission', name: 'Submission', node: 'Transmit',
      role: 'A human authorizes, then the case transmits — initial PAs over Da Vinci PAS (X12 278), appeals over the payer’s appeal channel.',
      gates: ['Human authorization — nothing transmits to the payer until a person approves'],
      fields: [
        { name: 'channel', type: 'Literal["pas","appeal_channel","fax"]' },
        { name: 'submitted_by', type: 'str' },
        { name: 'reference', type: 'str' },
      ],
    },
    {
      key: 'determination', name: 'Determination', node: 'Determination',
      role: 'The payer’s decision returns and is recorded against the case.',
      gates: [],
      branch: 'Approved → therapy · Pended → info request · Denied → Appeal',
      artifact: 'determination',
      fields: [
        { name: 'decision', type: 'Literal["approved","pended","denied"]' },
        { name: 'determination_id', type: 'str' },
        { name: 'time_to_therapy', type: 'duration' },
      ],
    },
    {
      key: 'appeal', name: 'Appeal', node: 'Routing',
      role: 'On a denial, escalate up the appeal ladder; the appeal argument is assembled and re-submitted on the same evidence.',
      gates: ['Within the appeal filing deadline — otherwise the window closes and the case is lost'],
      branch: 'internal L1 → L2 → peer-to-peer → external IRO → state DOI',
      loopsTo: 'Assembly',
      fields: [
        { name: 'level', type: 'Literal["internal_l1","internal_l2","peer_to_peer","external_iro","state_doi"]' },
        { name: 'deadline', type: 'date' },
        { name: 'decision_maker', type: 'str' },
      ],
    },
  ],
}

export const LIFECYCLE_HISTORY: VersionEntry<LifecycleSkeletonData>[] = [
  { version: 1, actor: ARTIFACT_ACTOR, timestamp: 'Jun 6, 2026', note: 'Initial full-lifecycle skeleton', deltas: ['Initial version'], snapshot: LIFECYCLE_SKELETON_V1 },
]

export function computeSkeletonDeltas(prev: LifecycleSkeletonData, next: LifecycleSkeletonData): string[] {
  const d = diffList(prev.stages, next.stages, 'stage', s => s.name || '(unnamed)')
  return d.length ? d : ['No changes']
}

export function groupStagesIntoPhases(stages: LifecycleStage[]): { label: string; stages: LifecycleStage[] }[] {
  const phases: { label: string; stages: LifecycleStage[] }[] = []
  for (const s of stages) {
    const label = PHASE_BY_KEY[s.key] ?? s.name
    const last = phases[phases.length - 1]
    if (PHASE_BY_KEY[s.key] && last && last.label === label) last.stages.push(s)
    else phases.push({ label, stages: [s] })
  }
  return phases
}

export function swapStages(stages: LifecycleStage[], i: number, dir: -1 | 1): LifecycleStage[] {
  const j = i + dir
  if (j < 0 || j >= stages.length) return stages
  const next = [...stages]
  ;[next[i], next[j]] = [next[j], next[i]]
  return next
}
