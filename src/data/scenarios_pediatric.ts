import type { ScenarioConfig } from '../types'

export const pediatricScenario: ScenarioConfig = {
  id: 'pediatric-esomeprazole',
  drugKey: 'esomeprazole',
  configFile: 'esomeprazole_uhc_pediatric.json',
  drug: 'Nexium (esomeprazole) 20 mg for Oral Suspension',
  manufacturer: 'AstraZeneca',
  plan: 'UnitedHealthcare Choice Plus',
  planId: 'UHC-CHOICE-2026',
  categoryKey: 'gastroenterology',
  categoryLabel: 'Gastroenterology',
  diagnosis: 'Gastroesophageal Reflux Disease with Erosive Esophagitis — Pediatric (K21.0)',
  denialReason: 'Partial approval: 28 of 56 days authorized on 2026-10-28; 2026-11-13 appeal response upholds 28 days and offers a peer-to-peer review',
  clientType: 'patient',
  criteriaResults: [
    {
      rule: { type: 'diagnostic', label: 'Confirmed GERD Diagnosis with Erosive Esophagitis (K21.0)' },
      status: 'found',
      note: 'Page 1 — Upper endoscopy 2026-10-14 confirms LA Grade B erosive esophagitis. Pediatric GI consult 2026-10-21 confirms ICD-10 K21.0, weight 23 kg, and Nexium suspension 20 mg once daily × 56 days.',
      docSource: 'Pediatric GI Consult',
    },
    {
      rule: { type: 'safety', label: 'Documented Oral-Motor Dysphagia — Tablet/Capsule PPIs Cannot Be Safely Swallowed' },
      status: 'found',
      note: 'Page 2 — Speech-language pathology evaluation 2026-10-07 documents oral-motor dysphagia; tablets and capsules are unsafe and liquid formulation is required from the start on the swallowing-limitation pathway.',
      docSource: 'Speech-Language Pathology Evaluation',
    },
    {
      rule: { type: 'temporal', label: 'Tablet PPI Step Therapy — Bypassed via Swallowing-Limitation Pathway (No Tablet Trial)' },
      status: 'not_required',
      note: 'Page 3 — No tablet trial conducted; liquid suspension was requested on the swallowing-limitation pathway from the start (PA request filed 2026-10-23, claim DOS 2026-10-23).',
      docSource: 'Outpatient Visit Notes',
    },
    {
      rule: { type: 'diagnostic', label: 'Patient Age ≥ 6 Years' },
      status: 'found',
      note: 'DOB 01/15/2019; age 7 at the October 2026 request.',
      docSource: 'Pediatric GI Consult',
    },
  ],
  citations: {
    'Confirmed GERD Diagnosis with Erosive Esophagitis (K21.0)': {
      source: 'Pediatric GI Consult', page: 'p. 1',
      text: '2026-10-14 upper endoscopy: LA Grade B erosive esophagitis. 2026-10-21 GI consult: K21.0; weight 23 kg; Nexium suspension 20 mg once daily × 56 days.',
    },
    'Documented Oral-Motor Dysphagia — Tablet/Capsule PPIs Cannot Be Safely Swallowed': {
      source: 'Speech-Language Pathology Evaluation', page: 'p. 2',
      text: '2026-10-07 SLP evaluation — oral-motor dysphagia; tablets and capsules unsafe; liquid required. PA filed 2026-10-23 on the swallowing-limitation pathway.',
    },
    'Tablet PPI Step Therapy — Bypassed via Swallowing-Limitation Pathway (No Tablet Trial)': {
      source: 'Outpatient Visit Notes', page: 'p. 3',
      text: 'No tablet trial: Nexium suspension 20 mg once daily × 56 days requested from the start on the swallowing-limitation pathway (claim date of service 2026-10-23).',
    },
    'Patient Age ≥ 6 Years': {
      source: 'Pediatric GI Consult', page: 'p. 1',
      text: 'DOB 01/15/2019; consult dated 2026-10-21.',
    },
  },
  payerCounterOffer: {
    date: '2026-10-28',
    summary: 'Partial approval 2026-10-28: 28 of 56 days approved for Nexium suspension 20 mg once daily; 2026-11-13 response upholds 28 days and offers a peer-to-peer review.',
    newDenialReason: 'Duration limited to 28 of 56 days (prescribed 20 mg once daily × 56 days; policy states authorization will be issued for 12 months)',
    approvedDose: '28 of 56 days at 20 mg once daily (partial approval)',
  },
  round2Appeal: {
    keyArgument: 'Appeal 2026-11-03 requests the full 56-day course (Nexium suspension 20 mg once daily × 56 days; patient 23 kg, DOB 2019-01-15, LA Grade B erosive esophagitis). The policy states authorization will be issued for 12 months, and the 2026-11-13 payer response upholding 28 of 56 days offers a peer-to-peer review.',
    requiredDose: '20 mg once daily × 56 days (full prescribed course; policy authorization period 12 months)',
  },
  timeline: [
    { label: 'PA Filed',       date: '2026-10-23', status: 'done'    as const, note: 'Claim DOS · swallowing-limitation pathway' },
    { label: 'Partial Approval', date: '2026-10-28', status: 'done'  as const, note: '28 of 56 days approved'                    },
    { label: 'Appeal Filed',   date: '2026-11-03', status: 'done'    as const, note: 'Full 56-day course requested'              },
    { label: 'Payer Response', date: '2026-11-13', status: 'flagged' as const, note: 'Upholds 28 days · peer-to-peer offered'    },
  ],
  payerResponseAnalysis: {
    responseType: 'partial_approval' as const,
    aiFlag: 'Partial approval covers 28 of 56 days (policy states authorization will be issued for 12 months)',
    aiRationale: 'Prescribed 2026-10-21: Nexium suspension 20 mg once daily × 56 days (23 kg). Payer partial approval 2026-10-28 covers 28 of 56 days; 2026-11-03 appeal requested the full course and 2026-11-13 payer response upheld 28 days and offered a peer-to-peer review.',
    ctaAccept: 'Accept 28-Day Partial Approval',
    ctaDispute: 'Prepare Peer-to-Peer / Dispute Duration',
  },
  configJson: `{
"policy_id": "esomeprazole-uhc-pediatric-v1",
"target_drug": "esomeprazole",
"carrier": "unitedhealthcare",
"formulary_class": "step_therapy_ppi_suspension",
"step_therapy_rules": [
  { "required_agents": ["omeprazole", "pantoprazole", "rabeprazole"], "form": "tablet_capsule", "logic": "all_of", "bypass": "swallowing_limitation" }
],
"swallowing_limitation_bypass": [
  { "reason": "oral_motor_difficulty", "accepted": true },
  { "reason": "dysphagia", "accepted": true }
],
"diagnostic_rules": [
  { "condition_category": "GERD", "icd10": "K21.0", "must_be_present": true }
]
}`,
}
