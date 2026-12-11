import type { ScenarioConfig } from '../types'

export const livdelziScenario: ScenarioConfig = {
  id: 'gilead-livdelzi',
  drugKey: 'livdelzi',
  configFile: 'livdelzi_cigna_hepatology.json',
  drug: 'Livdelzi (seladelpar)',
  manufacturer: 'Gilead Sciences',
  plan: 'Cigna Healthcare PPO',
  planId: 'CIGNA-CNF877-2026',
  categoryKey: 'hepatology',
  categoryLabel: 'Hepatology',
  diagnosis: 'Primary Biliary Cholangitis (PBC) — K74.3',
  denialReason: 'Prior authorization criteria not met — 12 months of ursodiol therapy not established',
  clientType: 'patient',
  criteriaResults: [
    {
      rule: { type: 'diagnostic', label: 'Confirmed PBC Diagnosis (≥2 of 3 AASLD criteria)' },
      status: 'found',
      note: 'Page 1 — Hepatology consult 10/22/2026 confirms PBC. ALP 198 U/L on 10/14/2026; AMA-M2 titer 1:640 on 09/21/2026. Liver biopsy 09/09/2026: stage II–III fibrosis consistent with PBC. Meets 2 of 3 criteria: elevated ALP and positive AMA.',
      docSource: 'Hepatology Consult',
    },
    {
      rule: { type: 'diagnostic', label: 'Patient Age ≥ 18 Years' },
      status: 'found',
      note: 'Patient DOB 11/07/1970 meets the adult age requirement.',
      docSource: 'EHR demographics',
    },
    {
      rule: { type: 'temporal', label: 'Inadequate Response to Ursodiol ≥12 Months' },
      status: 'needs_review',
      note: 'Ursodiol began 02/26/2026, about eight months before the PA request on 11/03/2026. ALP remains elevated. Verify duration or documented intolerance.',
      docSource: 'Medication history',
    },
    {
      rule: { type: 'safety', label: 'No Current or Prior Hepatic Decompensation Event' },
      status: 'found',
      note: 'Hepatology notes through 10/2026 record no ascites, variceal bleeding or hepatic encephalopathy. MELD score 9.',
      docSource: 'Hepatology Consult',
    },
    {
      rule: { type: 'provider', label: 'Specialist Prescriber (Gastroenterologist / Hepatologist / Transplant Physician)' },
      status: 'found',
      note: 'The PA request identifies the prescriber as a board-certified hepatologist.',
      docSource: 'EHR PA Request Form',
    },
  ],
  citations: {
    'Confirmed PBC Diagnosis (≥2 of 3 AASLD criteria)':
      { source: 'Hepatology Consult', page: 'p. 1', text: 'ALP 198 U/L on 10/14/2026; AMA-M2 titer 1:640 on 09/21/2026. Liver biopsy 09/09/2026: portal inflammation, bile duct damage, stage II–III fibrosis. Diagnosis: Primary Biliary Cholangitis.' },
    'Patient Age ≥ 18 Years':
      { source: 'EHR demographics', page: 'Finding', text: 'Patient DOB 11/07/1970 meets the adult age requirement.' },
    'Inadequate Response to Ursodiol ≥12 Months':
      { source: 'Medication history', page: 'Finding', text: 'Ursodiol began 02/26/2026, about eight months before the PA request on 11/03/2026. ALP remains elevated. Verify duration or documented intolerance.' },
    'No Current or Prior Hepatic Decompensation Event':
      { source: 'Hepatology Consult', page: 'Finding', text: 'Hepatology notes through 10/2026 record no ascites, variceal bleeding or hepatic encephalopathy. MELD score 9.' },
    'Specialist Prescriber (Gastroenterologist / Hepatologist / Transplant Physician)':
      { source: 'EHR PA Request Form', page: 'Finding', text: 'The PA request identifies the prescriber as a board-certified hepatologist.' },
  },
  configJson: `{
"policy_id": "livdelzi-cigna-hepatology-v1",
"target_drug": "seladelpar",
"carrier": "cigna",
"diagnostic_rules": [
  { "condition_category": "Primary Biliary Cholangitis", "icd10": "K74.3",
    "requires_2_of": ["elevated_alp", "ama_or_pbc_ana", "liver_biopsy"],
    "specialist_required": ["gastroenterologist", "hepatologist", "liver_transplant_physician"] }
],
"temporal_rules": [
  { "intervention_target": "ursodiol",
    "minimum_duration_days": 365, "allows_intolerance_bypass": true }
],
"biomarker_rules": [
  { "biomarker_name": "ALP", "operator": ">", "comparator": "ULN", "max_age_days": 90 }
],
"safety_rules": [
  { "condition_category": "Hepatic decompensation (ascites, varices, encephalopathy, coagulopathy)",
    "must_be_present": false, "includes_history": true }
]
}`,
  timeline: [
    { label: 'PA Filed',      date: '11/03/2026', status: 'done'    as const, note: 'Cigna hepatology'                      },
    { label: 'Denial',        date: '11/17/2026', status: 'done'    as const, note: 'Ursodiol trial < 12 months'            },
    { label: 'Appeal Review', date: 'Pending',    status: 'pending' as const, note: 'Verify ursodiol duration / intolerance' },
  ],
}
