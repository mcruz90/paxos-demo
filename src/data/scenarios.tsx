import { type CaseTier, type CaseStatus, type Client, type ScenarioConfig, type UniversalPrimitive } from '../types'
import { clientDeadlineFields } from './caseDeadlines'
import { ozempicScenarios } from './scenarios_ozempic'
import { livdelziScenario } from './scenarios_livdelzi'
import { pediatricScenario } from './scenarios_pediatric'
import { scenarioHumiraCigna } from './scenarios_humira_cigna'

export const universalPrimitives: UniversalPrimitive[] = [
  {
    type: 'diagnostic',
    schemaClass: 'DiagnosticRule',
    name: 'Diagnostic Rule',
    description: 'Confirms the presence or absence of a clinical diagnosis. The retrieval agent scans ICD codes, specialist consult notes, and attending physician documentation.',
    params: ['condition_category: str', 'must_be_present: bool'],
  },
  {
    type: 'math',
    schemaClass: 'BiomarkerRule',
    name: 'Biomarker / Math Rule',
    description: 'Compares an extracted lab value against a threshold. Supports absolute values, multiples of the upper limit of normal (ULN), and recency windows on lab dates.',
    params: ['biomarker_name: str', 'operator: Literal[">=","<=","==",">","<"]', 'absolute_threshold: float | None', 'multiplier_of_uln: float | None', 'max_age_days: int'],
  },
  {
    type: 'temporal',
    schemaClass: 'TemporalRule',
    name: 'Temporal Rule',
    description: 'Verifies that a prior line of therapy was administered for a minimum duration. Supports clinical intolerance as a documented bypass condition.',
    params: ['intervention_target: str', 'minimum_duration_days: int', 'allows_intolerance_bypass: bool'],
  },
  {
    type: 'safety',
    schemaClass: 'DiagnosticRule (must_be_present=False)',
    name: 'Safety / Contraindication Rule',
    description: 'A hard exclusion gate. If the contraindicated condition is documented in the chart, the pipeline halts and returns Denied — regardless of other criteria.',
    params: ['condition_category: str', 'must_be_present: False  # always False for safety gates'],
  },
  {
    type: 'provider',
    schemaClass: 'ProviderRule',
    name: 'Provider / Specialist Rule',
    description: 'Confirms that the requesting or co-signing provider meets the payer\'s specialty and credentialing requirements. The retrieval agent checks NPI records, board certifications, and the ordering provider field on the PA form.',
    params: ['required_specialty: str', 'must_be_ordering_provider: bool', 'accepts_cosignature: bool'],
  },
  {
    type: 'quantity',
    schemaClass: 'QuantityRule',
    name: 'Dose / Quantity Rule',
    description: 'Verifies that the requested dose or dispensed quantity falls within payer-approved bounds. Supports weight-based and age-based dose calculations. Distinct from BiomarkerRule — this checks the requested treatment, not a lab measurement.',
    params: ['dose_unit: Literal["mcg","mg","mg/kg","mg/kg/day","mL","L","units"]', 'min_dose: float | None', 'max_dose: float | None', 'weight_based: bool', 'max_supply_days: int | None'],
  },
]

// ---------------------------------------------------------------------------
// Layer 2 — Drug × Carrier Configurations
// ---------------------------------------------------------------------------

export const scenarios: Record<string, ScenarioConfig> = {
  // ── Humira × Cigna RA appeal — authored from the real IP0652 policy by the
  // golden-set governance pass (anchor `humira_cigna`). Data lives in its own
  // module; registered here. ─────────────────────────────────────────────────
  'humira-cigna': scenarioHumiraCigna,

  ...ozempicScenarios,
  'gilead-livdelzi': livdelziScenario,
  'pediatric-esomeprazole': pediatricScenario,
}

// ---------------------------------------------------------------------------
// Operating tenant — the single customer whose PA team uses the Operate layer.
// The demo operates as one integrated health system; every case below is one of
// this tenant's patients, sourced from its EHR. (Manufacturer/sponsor personas
// get a separate read-only analytics surface, not this operator queue.)
// ---------------------------------------------------------------------------

export const TENANT = {
  name: 'Meridian Health System',
  type: 'Integrated health system',
  source: 'Epic · FHIR',
}

// ---------------------------------------------------------------------------
// Case queue — this tenant's in-flight PA cases (one per patient)
// ---------------------------------------------------------------------------

export const initialClients: Client[] = [
  {
    id: 4, name: 'Case #PH-3101', patientRef: 'PT-3101', drug: 'Ozempic', categoryLabel: 'Endocrinology',
    patientDisplayName: 'Robert Chen',   patientDob: '03/14/1972', payer: 'Cigna',
    gapSummary: 'Prescriber attestation needed — BMI note triggers T2DM-only indication review',
    status: 'exception',        clientType: 'patient', lastUpdated: 'Dec 4, 2026',
    scenarioId: 'novo-ozempic-docgap',    ...clientDeadlineFields(scenarios['novo-ozempic-docgap']),
  },
  {
    id: 0, name: 'Case #PH-3098', patientRef: 'PT-3098', drug: 'Ozempic', categoryLabel: 'Endocrinology',
    patientDisplayName: 'Anita Patel',   patientDob: '08/22/1985', payer: 'Cigna',
    gapSummary: 'All criteria satisfied — ready for coordinator sign-off and PAS submission',
    status: 'ready_for_review', clientType: 'patient', lastUpdated: 'Dec 4, 2026',
    scenarioId: 'novo-ozempic-initial',   ...clientDeadlineFields(scenarios['novo-ozempic-initial']),
  },
  {
    id: 1, name: 'Case #PH-3102', patientRef: 'PT-3102', drug: 'Ozempic', categoryLabel: 'Endocrinology',
    // DOB follows the shared ozempic scenario narrative (03/14/1972) — the
    // parity guard requires the banner to agree with the rendered chart.
    patientDisplayName: 'Margaret Vance', patientDob: '03/14/1972', payer: 'Cigna',
    gapSummary: 'Appeal letter drafted — T2DM indication dispute, coordinator review needed',
    status: 'ready_for_review', clientType: 'patient', lastUpdated: 'Nov 9, 2026',
    scenarioId: 'novo-ozempic',           ...clientDeadlineFields(scenarios['novo-ozempic']),
  },
  {
    id: 2, name: 'Case #PH-4201', patientRef: 'PT-4201', drug: 'Esomeprazole Susp.', categoryLabel: 'Gastroenterology',
    patientDisplayName: 'Lucas Rivera',   patientDob: '01/15/2019',  payer: 'UnitedHealthcare',
    gapSummary: 'Partial approval: 28 of 56 days approved (2026-10-28); 2026-11-13 response upholds 28 days and offers peer-to-peer',
    status: 'payer_response',   clientType: 'patient', lastUpdated: 'Nov 13, 2026',
    scenarioId: 'pediatric-esomeprazole', ...clientDeadlineFields(scenarios['pediatric-esomeprazole']),
  },
  {
    id: 3, name: 'Case #PH-2847', patientRef: 'PT-2847', drug: 'Livdelzi', categoryLabel: 'Hepatology',
    patientDisplayName: 'Diane Okafor',   patientDob: '11/07/1970',  payer: 'Cigna',
    gapSummary: 'Ursodiol trial duration falls short of the 12-month requirement',
    status: 'exception',        clientType: 'patient', lastUpdated: 'Nov 17, 2026',
    scenarioId: 'gilead-livdelzi',        ...clientDeadlineFields(scenarios['gilead-livdelzi']),
  },
  {
    id: 5, name: 'Case #PH-5177', patientRef: 'PT-5177', drug: 'Humira', categoryLabel: 'Rheumatology',
    patientDisplayName: 'Yvonne Castellano', patientDob: '05/19/1968', payer: 'Cigna',
    gapSummary: 'Non-preferred brand denial — preferred-product exception needs documented biosimilar failure',
    status: 'exception',        clientType: 'patient', lastUpdated: 'Nov 20, 2026',
    scenarioId: 'humira-cigna',           ...clientDeadlineFields(scenarios['humira-cigna']),
  },
]


// ---------------------------------------------------------------------------
// Shared display helpers
// ---------------------------------------------------------------------------
// Joyride guided tour — 18 steps across all views
// ---------------------------------------------------------------------------


export function getCaseTier(client: Client): CaseTier {
  if (client.status === 'exception') return 'exception'
  if (client.status === 'awaiting_documentation') return 'complex'
  if (client.status === 'payer_response') return 'complex'
  return 'routine'
}

// Lifecycle stage of a case, derived from its scenario — the realistic worklist
// dimension that distinguishes a new prior-auth request from an appeal of a
// denial. Single source of truth: the scenario's `lifecycle` field.
export type CaseStage = 'Initial PA' | 'Appeal'
export function getCaseStage(client: Client): CaseStage {
  return scenarios[client.scenarioId]?.lifecycle === 'initial_pa' ? 'Initial PA' : 'Appeal'
}

/** Generates a random PH-NNNN case reference number (4 digits, 1000–9999). */
export function newCaseRef(): string {
  return `PH-${Math.floor(Math.random() * 9000) + 1000}`
}

/** Human-readable status label for the coordinator-facing queue and dashboard. */
export const CASE_STATUS_LABEL: Record<CaseStatus, string> = {
  ready_for_review:       'Ready for Review',
  payer_response:         'Awaiting Payer Response',
  exception:              'Action Required',
  awaiting_documentation: 'Awaiting Documentation',
  processing:             'Processing',
  submitted:              'Submitted',
}

/** Case names shown in the EvalDashboard active-pipeline strip (derived from initialClients). */
export const PIPELINE_CASE_IDS = ['PH-3102', 'PH-4201', 'PH-2847'] as const
