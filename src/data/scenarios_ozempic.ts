import type { CriterionResult, ScenarioConfig, SourceDocument } from '../types'

// Single source of truth for the Ozempic × Cigna policy pack — shared by the
// initial-PA case and the appeal case, since both resolve the SAME registry pack
// (ozempic_cigna_base). Reinforces the platform "one pack, reused across the
// lifecycle" story.
const ozempicCignaConfigJson = `{
  "policy_id": "ozempic-cigna-base-v1",
  "target_drug": "semaglutide",
  "carrier": "cigna",
  "policy_ref": "cnf_360",
  "diagnostic_rules": [
    { "condition_category": "Type 2 Diabetes Mellitus", "must_be_present": true },
    { "condition_category": "Patient age", "operator": ">=", "threshold": 18, "unit": "years" }
  ],
  "safety_rules": [
    { "condition_category": "Concomitant GLP-1 or GLP-1/GIP agonist",
      "must_be_present": false,
      "examples": ["Wegovy", "Trulicity", "Mounjaro", "Saxenda", "Zepbound"] }
  ],
  "custom_rules": [
    { "rule_id": "indication_t2dm_only",
      "description": "Indication must be T2DM glycemic control; weight-loss use is not covered under this policy (Wegovy/Saxenda/Zepbound are governed by a separate obesity-management policy)" }
  ]
}`

// One patient's evidence, shared across the PH-3101 (denied initial PA) → PH-3102
// (appeal) journey. The initial PA is filed with all four criteria satisfied;
// Cigna denies it on an indication-clarification technicality (BMI + weight-management
// note triggers payer scrutiny); the appeal asserts the very same documented evidence.
// Single source of truth so both stages can't drift apart.
//
// cnf_360 criteria (no HbA1c threshold, no metformin step therapy, no MTC gate):
//   1. Confirmed T2DM diagnosis
//   2. Patient age ≥ 18
//   3. No concomitant GLP-1 or GLP-1/GIP agonist
//   4. Indication limited to T2DM glycemic control (not weight loss) — needs_review
const ozempicCriteria: CriterionResult[] = [
  {
    rule: { type: 'diagnostic', label: 'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)' },
    status: 'found',
    note: 'Page 1 — Endocrinology consult confirms T2DM (E11.9), established 2021. ICD-10 documented in chart since 2019; fasting glucose 187 mg/dL confirming active disease.',
    docSource: 'Specialist Consult (Endocrinology)',
  },
  {
    rule: { type: 'diagnostic', label: 'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)' },
    status: 'found',
    note: 'Page 1 — Patient DOB 03/14/1972; age 52 at time of request. Cigna cnf_360 minimum age 18 years met.',
    docSource: 'Specialist Consult (Endocrinology)',
  },
  {
    rule: { type: 'safety', label: 'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List' },
    status: 'found',
    note: 'Page 3 — Current medication list reviewed 03/14/2024: metformin 1000mg BID, lisinopril 10mg, atorvastatin 40mg. No other GLP-1 or GLP-1/GIP agonist (Wegovy, Trulicity, Mounjaro, Saxenda, Zepbound) on active list.',
    docSource: 'Medication List',
  },
  {
    rule: { type: 'custom', label: 'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)' },
    status: 'needs_review',
    note: 'Chart includes BMI 33.2 kg/m² and notation "weight management goals discussed" from 01/10/2024 visit. Cigna cnf_360 excludes weight-loss use — payer requests prescriber attestation that Ozempic is prescribed solely for T2DM glycemic control.',
    docSource: 'Office Visit Notes',
    suggestedAction: 'Obtain a brief prescriber attestation confirming Ozempic is prescribed for T2DM glycemic control (not weight management). The BMI documentation alone does not displace the T2DM indication; a single-sentence clinical rationale from the endocrinologist is sufficient.',
    workflowPlan: {
      action: 'Request prescriber attestation: Ozempic prescribed for T2DM glycemic control only (not weight loss / obesity management)',
      recipient: 'Prescriber (Endocrinology)',
      channel: 'EHR task / fax to clinic',
      turnaround: '2 business days',
    },
  },
]

const ozempicCitations: ScenarioConfig['citations'] = {
  'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)':
    { source: 'Specialist Consult (Endocrinology)', page: 'p. 1', text: 'Endocrinology consult 02/08/2024 — T2DM (E11.9) established 2021. ICD-10 on file since 2019. Fasting glucose 187 mg/dL confirming active disease.' },
  'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)':
    { source: 'Specialist Consult (Endocrinology)', page: 'p. 1', text: 'Patient DOB 03/14/1972 — age 52 at time of request (03/14/2024). Cigna GLP-1 policy minimum age 18 years met.' },
  'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List':
    { source: 'Medication List', page: 'p. 3', text: 'Active medication list 03/14/2024: metformin 1000mg BID, lisinopril 10mg, atorvastatin 40mg. No GLP-1 or GLP-1/GIP agonist active.' },
  'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)':
    { source: 'Office Visit Notes', page: 'p. 2', text: 'Office visit 01/10/2024 — BMI 33.2 kg/m². Note: "weight management goals discussed." Prescriber attestation required confirming T2DM glycemic control as sole indication for Ozempic.' },
}

// Rendered source-document bodies behind the Ozempic appeal (novo-ozempic).
// Each criterion's cited block carries the SAME text as its citation snippet
// above (verbatim grounding — the sourceDocuments parity test enforces this);
// the surrounding blocks are authored synthetic context. Patient: Margaret
// Vance (Case #PH-3102). All demo-synthetic — no real patient data.
const ozempicSourceDocuments: SourceDocument[] = [
  {
    id: 'doc-denial',
    title: 'Cigna — Coverage Determination',
    source: 'Cigna Coverage Determination Letter',
    meta: 'CIGNA-CNF360-2024 · issued Jun 8, 2026 · ref DEN-77120',
    blocks: [
      { text: 'Dear Ms. Vance,' },
      { text: 'This letter concerns the prior authorization request for Ozempic (semaglutide) submitted under plan Cigna Connect 500 PPO.' },
      { text: 'Coverage is denied: the indication is not confirmed as limited to Type 2 Diabetes Mellitus glycemic control. The chart documents BMI 33.2 kg/m² and weight-management goals, which may indicate weight-loss use excluded under policy cnf_360.' },
      { text: 'You may appeal this determination within 180 days. A prescriber attestation addressing the indication may be included with the appeal.' },
    ],
  },
  {
    id: 'doc-consult',
    title: 'Specialist Consult — Endocrinology',
    source: 'Specialist Consult (Endocrinology)',
    meta: 'encounter 02/08/2024 · p. 1 · source: Epic',
    blocks: [
      { text: 'Endocrinology consultation — reason for visit: glycemic management, GLP-1 initiation review.' },
      { text: 'Endocrinology consult 02/08/2024 — T2DM (E11.9) established 2021. ICD-10 on file since 2019. Fasting glucose 187 mg/dL confirming active disease.', criterionLabel: 'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)' },
      { text: 'Patient DOB 03/14/1972 — age 52 at time of request (03/14/2024). Cigna GLP-1 policy minimum age 18 years met.', criterionLabel: 'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)' },
      { text: 'Plan: continue metformin; initiate GLP-1 agonist for glycemic control per ADA guidance.' },
    ],
  },
  {
    id: 'doc-meds',
    title: 'Active Medication List',
    source: 'Medication List',
    meta: 'reviewed 03/14/2024 · p. 3 · source: Epic',
    blocks: [
      { text: 'Active medication list 03/14/2024: metformin 1000mg BID, lisinopril 10mg, atorvastatin 40mg. No GLP-1 or GLP-1/GIP agonist active.', criterionLabel: 'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List' },
      { text: 'Allergies: NKDA. Reconciliation performed at 03/14/2024 visit.' },
    ],
  },
  {
    id: 'doc-visit',
    title: 'Office Visit Notes',
    source: 'Office Visit Notes',
    meta: 'visit 01/10/2024 · p. 2 · source: Epic',
    blocks: [
      { text: 'Office visit 01/10/2024 — BMI 33.2 kg/m². Note: "weight management goals discussed." Prescriber attestation required confirming T2DM glycemic control as sole indication for Ozempic.', criterionLabel: 'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)' },
      { text: 'Follow-up scheduled; labs ordered. Counseling on diet and activity documented.' },
    ],
  },
]

export const ozempicScenarios: Record<string, ScenarioConfig> = {
  // ── Ozempic family: Cigna base ──────────────────────────────────────────────
  'novo-ozempic': {
    id: 'novo-ozempic',
    drugKey: 'ozempic',
    configFile: 'ozempic_cigna_base.json',
    drug: 'Ozempic (semaglutide)',
    manufacturer: 'Novo Nordisk',
    plan: 'Cigna Connect 500 PPO',
    planId: 'CIGNA-CNF360-2024',
    categoryKey: 'endocrinology',
    categoryLabel: 'Endocrinology',
    diagnosis: 'Type 2 Diabetes Mellitus (E11.9)',
    denialReason: 'Indication not confirmed as limited to T2DM glycemic control — chart documents BMI 33.2 and weight management goals, which may indicate weight-loss use excluded under cnf_360',
    clientType: 'patient',
    criteriaResults: ozempicCriteria,
    citations: ozempicCitations,
    sourceDocuments: ozempicSourceDocuments,
    configJson: ozempicCignaConfigJson,
    timeline: [
      { label: 'PA Filed',      date: 'Jun 5, 2026',  status: 'done'    as const, note: 'Cigna GLP-1 review'    },
      { label: 'Denial',        date: 'Jun 8, 2026',  status: 'done'    as const, note: 'Indication unclear'    },
      { label: 'Coord. Review', date: 'Pending',       status: 'pending' as const, note: 'Appeal letter drafted' },
    ],
  },

  // ── Ozempic family: Cigna initial PA — front-of-lifecycle happy path ─────────
  // Same pack as novo-ozempic (the appeal), DIFFERENT patient. This is a NEW PA
  // request assembled from a complete chart and filed via Da Vinci PAS — the
  // high-volume routine base. Approved on first pass (fast time-to-therapy).
  'novo-ozempic-initial': {
    id: 'novo-ozempic-initial',
    drugKey: 'ozempic',
    configFile: 'ozempic_cigna_base.json',
    drug: 'Ozempic (semaglutide)',
    manufacturer: 'Novo Nordisk',
    plan: 'Cigna Connect 500 PPO',
    planId: 'CIGNA-CNF360-2024',
    categoryKey: 'endocrinology',
    categoryLabel: 'Endocrinology',
    diagnosis: 'Type 2 Diabetes Mellitus (E11.9)',
    denialReason: 'Initial prior authorization — no prior denial',
    clientType: 'patient',
    lifecycle: 'initial_pa',
    paRequired: {
      required: true,
      basis: "CRD pre-check: Cigna requires prior authorization for GLP-1 agonists under CIGNA-CNF360-2024 (nonformulary GLP-1 tier, cnf_360). PA required for semaglutide — proceed to assemble the request.",
    },
    requestedTherapy: 'Ozempic (semaglutide) 0.5 mg subcutaneous once weekly — 90-day supply, 3 refills',
    criteriaResults: [
      {
        rule: { type: 'diagnostic', label: 'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)' },
        status: 'found',
        note: 'Page 1 — Endocrinology consult 06/12/2026 confirms T2DM (E11.9), established 2022.',
        docSource: 'Specialist Consult (Endocrinology)',
      },
      {
        rule: { type: 'diagnostic', label: 'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)' },
        status: 'found',
        note: 'Page 1 — Patient DOB 08/22/1985; age 40 at time of request. Cigna cnf_360 minimum age 18 years met.',
        docSource: 'Specialist Consult (Endocrinology)',
      },
      {
        rule: { type: 'safety', label: 'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List' },
        status: 'found',
        note: 'Page 3 — Medication list reviewed 06/12/2026: metformin 500mg BID, empagliflozin 10mg. No GLP-1 or GLP-1/GIP agonist on active list.',
        docSource: 'Medication List',
      },
      {
        rule: { type: 'custom', label: 'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)' },
        status: 'found',
        note: 'Page 2 — Prescriber attestation on file: Ozempic prescribed for T2DM glycemic control per ADA 2024 guidelines. No obesity-management indication documented.',
        docSource: 'Office Visit Notes',
      },
    ],
    citations: {
      'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)':
        { source: 'Specialist Consult (Endocrinology)', page: 'p. 1', text: 'Endocrinology consult 06/12/2026 — T2DM (E11.9) established 2022. HbA1c trend: 8.1% → 8.6% over 12 months on oral therapy.' },
      'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)':
        { source: 'Specialist Consult (Endocrinology)', page: 'p. 1', text: 'Patient DOB 08/22/1985 — age 40 at time of request (06/2026). Cigna GLP-1 policy minimum age 18 years met.' },
      'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List':
        { source: 'Medication List', page: 'p. 3', text: 'Active medication list 06/12/2026: metformin 500mg BID, empagliflozin 10mg. No GLP-1 or GLP-1/GIP agonist active.' },
      'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)':
        { source: 'Office Visit Notes', page: 'p. 2', text: 'Prescriber attestation 06/12/2026 — Ozempic prescribed for T2DM glycemic control per ADA 2024 guidelines. No weight-management indication documented.' },
    },
    configJson: ozempicCignaConfigJson,
    paOutcome: {
      decision: 'approved',
      determinationId: 'AUTH-7741299',
      timeToTherapy: '2 days',
      note: 'Cigna approved the request as filed via Da Vinci PAS. Authorization valid 12 months. Patient can begin therapy without delay.',
    },
    timeline: [
      { label: 'Order Received', date: 'Jun 16, 2026', status: 'done'    as const, note: 'Rx from Epic'         },
      { label: 'PA Required',    date: 'Jun 16, 2026', status: 'done'    as const, note: 'CRD: PA needed'       },
      { label: 'Request Assembled', date: 'Jun 17, 2026', status: 'done' as const, note: 'DTR + PAS bundle'     },
      { label: 'Coord. Review',  date: 'Pending',        status: 'pending' as const, note: 'Ready to file'      },
    ],
  },

  // ── Ozempic family: Cigna initial PA — pre-submission documentation gap ───────
  // PH-3101: AI assembled the PA request from the chart and detected an unresolved
  // required item before submission — the indication criterion (T2DM-only) is
  // needs_review because the chart includes a BMI note + "weight management goals
  // discussed". The request is NOT filed; a prescriber attestation is dispatched
  // first. Once received, PAS submission proceeds without further denial risk.
  'novo-ozempic-docgap': {
    id: 'novo-ozempic-docgap',
    drugKey: 'ozempic',
    configFile: 'ozempic_cigna_base.json',
    drug: 'Ozempic (semaglutide)',
    manufacturer: 'Novo Nordisk',
    plan: 'Cigna Connect 500 PPO',
    planId: 'CIGNA-CNF360-2024',
    categoryKey: 'endocrinology',
    categoryLabel: 'Endocrinology',
    diagnosis: 'Type 2 Diabetes Mellitus (E11.9)',
    denialReason: 'Pre-submission documentation gap: prescriber attestation of T2DM-only indication required — chart BMI 33.2 and weight management note must be clarified before PA request can be filed',
    clientType: 'patient',
    lifecycle: 'initial_pa',
    paRequired: {
      required: true,
      basis: "CRD pre-check: Cigna requires prior authorization for GLP-1 agonists under CIGNA-CNF360-2024 (nonformulary GLP-1 tier, cnf_360). PA required for semaglutide — proceed to assemble the request.",
    },
    requestedTherapy: 'Ozempic (semaglutide) 0.5 mg subcutaneous once weekly — 90-day supply, 3 refills',
    criteriaResults: ozempicCriteria,
    citations: ozempicCitations,
    configJson: ozempicCignaConfigJson,
    timeline: [
      { label: 'Order Received',    date: 'Jun 3, 2026', status: 'done'    as const, note: 'Rx from Epic'                 },
      { label: 'PA Required',       date: 'Jun 3, 2026', status: 'done'    as const, note: 'CRD: PA needed'               },
      { label: 'Documentation Gap', date: 'Jun 5, 2026', status: 'flagged' as const, note: 'Indication attestation needed' },
    ],
  },

}
