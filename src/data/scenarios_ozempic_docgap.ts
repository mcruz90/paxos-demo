import type { CriterionResult, ScenarioConfig } from '../types'

// Own-dated evidence fork for PH-3101 (novo-ozempic-docgap — initial PA with
// pre-submission documentation gap). Preserves the exact cnf_360 narrative and
// wording of the appeal case while carrying current (Nov/Dec 2026) dates.
export const ozempicDocgapCriteria: CriterionResult[] = [
  {
    rule: { type: 'diagnostic', label: 'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)' },
    status: 'found',
    note: 'Page 1 — Endocrinology consult confirms T2DM (E11.9), established 2019. ICD-10 documented in chart since 2019; fasting glucose 187 mg/dL confirming active disease.',
    docSource: 'Specialist Consult (Endocrinology)',
  },
  {
    rule: { type: 'diagnostic', label: 'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)' },
    status: 'found',
    note: 'Page 1 — Patient DOB 03/14/1972; age 54 at time of request. Cigna cnf_360 minimum age 18 years met.',
    docSource: 'Specialist Consult (Endocrinology)',
  },
  {
    rule: { type: 'safety', label: 'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List' },
    status: 'found',
    note: 'Page 3 — Current medication list reviewed 12/04/2026: metformin 1000mg BID, lisinopril 10mg, atorvastatin 40mg. No other GLP-1 or GLP-1/GIP agonist (Wegovy, Trulicity, Mounjaro, Saxenda, Zepbound) on active list.',
    docSource: 'Medication List',
  },
  {
    rule: { type: 'custom', label: 'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)' },
    status: 'needs_review',
    note: 'Chart includes BMI 33.2 kg/m² and notation "weight management goals discussed" from 10/27/2026 visit. Cigna cnf_360 excludes weight-loss use — payer requests prescriber attestation that Ozempic is prescribed solely for T2DM glycemic control.',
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

export const ozempicDocgapCitations: ScenarioConfig['citations'] = {
  'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)':
    { source: 'Specialist Consult (Endocrinology)', page: 'p. 1', text: 'Endocrinology consult 11/19/2026 — T2DM (E11.9) established 2019. ICD-10 on file since 2019. Fasting glucose 187 mg/dL confirming active disease.' },
  'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)':
    { source: 'Specialist Consult (Endocrinology)', page: 'p. 1', text: 'Patient DOB 03/14/1972 — age 54 at time of request (12/04/2026). Cigna GLP-1 policy minimum age 18 years met.' },
  'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List':
    { source: 'Medication List', page: 'p. 3', text: 'Active medication list 12/04/2026: metformin 1000mg BID, lisinopril 10mg, atorvastatin 40mg. No GLP-1 or GLP-1/GIP agonist active.' },
  'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)':
    { source: 'Office Visit Notes', page: 'p. 2', text: 'Office visit 10/27/2026 — BMI 33.2 kg/m². Note: "weight management goals discussed." Prescriber attestation required confirming T2DM glycemic control as sole indication for Ozempic.' },
}
