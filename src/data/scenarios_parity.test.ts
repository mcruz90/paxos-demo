/**
 * Anchor-join parity guard — Slice 6, Sprint 1.
 *
 * Joins backend/evals/fixtures/scenarios.json (golden labels) with the
 * frontend scenarios map (src/data/scenarios.tsx) on the ANCHOR key and
 * asserts that anchor-level facts agree:
 *   - drug name (primary name before parenthetical)
 *   - submitted ICD-10 code appears in frontend diagnosis string
 *   - payer/plan name
 *   - configFile routing
 *
 * NOT tested here (diverge by design):
 *   - per-scenario ids (golden: ozempic_cigna_clinical_pa; frontend: novo-ozempic)
 *   - per-criterion narrative text
 *
 * This guard caught the K75.89 → K74.3 PBC ICD-10 bug and must catch
 * any future anchor-level drift between the golden set and the frontend.
 */

import { describe, it, expect } from 'vitest'
import { initialClients, scenarios } from './scenarios'
import goldenRaw from '../../backend/evals/fixtures/scenarios.json'
import seedsRaw from '../../backend/golden_set/seeds.py?raw'

// ---------------------------------------------------------------------------
// Load the golden scenarios fixture (static JSON import via Vite bundler)
// ---------------------------------------------------------------------------

interface GoldenCriteria {
  key: string
  rule_type: string
  ground_truth_status: string
}

interface GoldenSubmittedCodes {
  icd10: string[]
  ndc?: string
}

interface GoldenExpectedOutcome {
  appealable: boolean
  resolution_path: string
  primary_argument_key: string | null
  confidence: string
}

interface GoldenScenario {
  scenario_id: string
  anchor_id: string
  denial_type: string
  drug: string
  payer: string
  plan_id: string
  submitted_codes: GoldenSubmittedCodes
  criteria: GoldenCriteria[]
  expected_outcome: GoldenExpectedOutcome
}

interface GoldenFixture {
  schema_version: string
  scenarios: GoldenScenario[]
}

const _golden = goldenRaw as unknown as GoldenFixture

// ---------------------------------------------------------------------------
// Canonical anchor → frontend scenario key mapping
// Only the primary anchors (one per drug); clinical_pa scenarios only.
// ---------------------------------------------------------------------------

const ANCHOR_JOIN: Array<{
  anchorId: string
  frontendKey: string
  configFile: string
}> = [
  {
    anchorId: 'ozempic_cigna',
    frontendKey: 'novo-ozempic',
    configFile: 'ozempic_cigna_base.json',
  },
  {
    anchorId: 'esomeprazole_uhc_pediatric',
    frontendKey: 'pediatric-esomeprazole',
    configFile: 'esomeprazole_uhc_pediatric.json',
  },
  {
    anchorId: 'livdelzi_cigna_hepatology',
    frontendKey: 'gilead-livdelzi',
    configFile: 'livdelzi_cigna_hepatology.json',
  },
  {
    anchorId: 'humira_cigna',
    frontendKey: 'humira-cigna',
    configFile: 'humira_cigna_ip0652.json',
  },
]

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const criterionLabels: Record<string, Record<string, string>> = {
  ozempic_cigna: {
    t2dm_diagnosis: 'Confirmed Diagnosis: Type 2 Diabetes Mellitus (T2DM)',
    adult_age_threshold: 'Patient Age ≥ 18 Years (Ozempic Minimum Age Threshold)',
    no_concomitant_glp1: 'No Concomitant GLP-1 or GLP-1/GIP Agonist on Active Medication List',
    indication_t2dm_only: 'Indication Confirmed as T2DM Glycemic Control (Not Weight Loss)',
  },
  esomeprazole_uhc_pediatric: {
    gerd_diagnosis: 'Confirmed GERD Diagnosis with Erosive Esophagitis (K21.0)',
    age_6_or_older: 'Patient Age ≥ 6 Years',
    ppi_step_therapy: 'Tablet PPI Step Therapy — Bypassed via Swallowing-Limitation Pathway (No Tablet Trial)',
    swallowing_limitation: 'Documented Oral-Motor Dysphagia — Tablet/Capsule PPIs Cannot Be Safely Swallowed',
  },
  livdelzi_cigna_hepatology: {
    pbc_diagnosis: 'Confirmed PBC Diagnosis (≥2 of 3 AASLD criteria)',
    adult_age_18: 'Patient Age ≥ 18 Years',
    no_decompensation: 'No Current or Prior Hepatic Decompensation Event',
    specialist_prescriber: 'Specialist Prescriber (Gastroenterologist / Hepatologist / Transplant Physician)',
    udca_trial_duration: 'Inadequate Response to Ursodiol ≥12 Months',
  },
  humira_cigna: {
    ra_diagnosis: 'Confirmed Diagnosis: Seropositive Rheumatoid Arthritis (M05.79)',
    adult_age_18: 'Patient Age ≥ 18 Years (IP0652 §7.A.i)',
    csdmard_trial_methotrexate: 'Conventional Synthetic DMARD Trial ≥ 3 Months — Methotrexate (IP0652 §7.A.ii)',
    rheumatologist_prescriber: 'Prescribed by or in Consultation with a Rheumatologist (IP0652 §7.A.iii)',
    preferred_product_exception: 'Preferred-Product Step Therapy / Exception — Non-Preferred Brand Humira',
  },
}

function goldenClinicalPaFor(anchorId: string): GoldenScenario {
  const s = _golden.scenarios.find(
    (x) => x.anchor_id === anchorId && x.denial_type === 'clinical_pa',
  )
  if (!s) throw new Error(`No clinical_pa scenario for anchor ${anchorId}`)
  return s
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe('Anchor-join parity: golden scenarios.json ↔ frontend scenarios.tsx', () => {
  it('ANCHOR_JOIN covers every clinical_pa anchor in the golden set (fails closed on drift)', () => {
    // If a new anchor is added on the backend without a matching ANCHOR_JOIN
    // entry here, this must fail loudly instead of the new anchor silently
    // skipping every check below.
    const goldenAnchors = new Set(
      _golden.scenarios
        .filter((s) => s.denial_type === 'clinical_pa')
        .map((s) => s.anchor_id),
    )
    const joinedAnchors = new Set(ANCHOR_JOIN.map((a) => a.anchorId))
    expect(joinedAnchors).toEqual(goldenAnchors)
  })

  for (const { anchorId, frontendKey, configFile } of ANCHOR_JOIN) {
    const golden = goldenClinicalPaFor(anchorId)
    const fe = scenarios[frontendKey]

    describe(`anchor=${anchorId}`, () => {
      it('frontend scenario key is defined', () => {
        expect(fe).toBeDefined()
      })

      it('configFile routing matches', () => {
        expect(fe.configFile).toBe(configFile)
      })

      it('primary drug name agrees (brand name, first word)', () => {
        // Compare the first word of the drug string — the brand name.
        // Robust to format differences like "Nexium for Oral Suspension (esomeprazole)"
        // vs "Nexium (esomeprazole) 10mg..." — both brand names are "nexium".
        const goldenBrand = golden.drug.split(/[\s(]/)[0].toLowerCase()
        const feBrand = fe.drug.split(/[\s(]/)[0].toLowerCase()
        expect(feBrand).toBe(goldenBrand)
      })

      it('submitted ICD-10 code appears in frontend diagnosis string', () => {
        const icd = golden.submitted_codes.icd10[0]
        expect(fe.diagnosis).toContain(icd)
      })

      it('payer name agrees (case-insensitive first word)', () => {
        // Cigna Healthcare PPO vs "Cigna Connect 500 PPO" — both start with "Cigna".
        // UHC vs "UnitedHealthcare Choice Plus" — golden payer starts with "United".
        // Compare first word only: robust to plan-name variants.
        const goldenFirst = golden.payer.split(' ')[0].toLowerCase()
        const feFirst = fe.plan.split(' ')[0].toLowerCase()
        expect(feFirst).toBe(goldenFirst)
      })

      it('covers every golden and frontend criterion exactly once', () => {
        const labels = criterionLabels[anchorId]
        expect(Object.keys(labels).sort()).toEqual(golden.criteria.map(c => c.key).sort())
        expect(fe.criteriaResults.map(c => c.rule.label).sort()).toEqual(Object.values(labels).sort())
        expect(new Set(Object.values(labels)).size).toBe(golden.criteria.length)
      })

      for (const { key, ground_truth_status } of golden.criteria) {
        it(`matches golden status for ${key}`, () => {
          expect(['found', 'needs_review', 'conflict', 'not_required']).toContain(ground_truth_status)
          const label = criterionLabels[anchorId][key]
          const row = fe.criteriaResults.find(c => c.rule.label === label)
          expect(row?.status).toBe(ground_truth_status)
        })
      }

      it('matches appealability and resolution path to the frontend lifecycle', () => {
        const lifecycle = fe.lifecycle ?? 'appeal'
        expect(golden.expected_outcome.appealable).toBe(lifecycle === 'appeal')
        expect(golden.expected_outcome.resolution_path).toBe(lifecycle)
      })

      it('plan_id agrees', () => {
        expect(fe.planId).toBe(golden.plan_id)
      })
    })
  }
})

// ---------------------------------------------------------------------------
// Client ↔ scenario identity consistency.
//
// A scenario's authored narrative (criterion notes, citation snippets,
// source-document blocks) may state the patient's DOB. Every queue client
// bound to that scenario must carry the SAME DOB — the patient banner and the
// rendered chart sit on one screen, so a mismatch is a visible contradiction
// (this guard was added after Case #PH-3102 shipped with a banner DOB of
// 11/08/1967 over documents stating 03/14/1972).
// ---------------------------------------------------------------------------

describe('client DOB agrees with every DOB the scenario narrative states', () => {
  const DOB_RE = /DOB (\d{2}\/\d{2}\/\d{4})/g

  const narrativeDobs = (scenarioId: string): string[] => {
    const s = scenarios[scenarioId]
    const texts = [
      ...s.criteriaResults.map(c => c.note),
      ...Object.values(s.citations).map(c => c.text),
      ...(s.sourceDocuments ?? []).flatMap(d => d.blocks.map(b => b.text)),
    ]
    return [...new Set(texts.flatMap(t => [...t.matchAll(DOB_RE)].map(m => m[1])))]
  }

  for (const client of initialClients) {
    const stated = narrativeDobs(client.scenarioId)
    if (stated.length === 0 || !client.patientDob) continue
    it(`${client.name} (${client.patientDisplayName}) matches ${client.scenarioId}`, () => {
      expect(stated).toEqual([client.patientDob])
    })
  }
})

describe('Livdelzi dated evidence', () => {
  const fe = scenarios['gilead-livdelzi']
  const labels = criterionLabels.livdelzi_cigna_hepatology
  const golden = goldenRaw.scenarios.find(s => s.scenario_id === 'livdelzi_cigna_hepatology_clinical_pa')!
  for (const key of ['adult_age_18', 'no_decompensation', 'udca_trial_duration']) {
    it(`preserves the golden dates in the finding and citation for ${key}`, () => {
      const evidence = golden.criteria.find(c => c.key === key)!.evidence_summary
      const dates = evidence.match(/\b\d{2}\/(?:\d{2}\/)?\d{4}\b/g) ?? []
      expect(dates.length).toBeGreaterThan(0)
      const label = labels[key]
      for (const date of dates) {
        expect(fe.criteriaResults.find(c => c.rule.label === label)?.note).toContain(date)
        expect(fe.citations[label].text).toContain(date)
      }
    })
  }

  it('dates the filing to the request in the medication history', () => {
    const requestDate = golden.criteria.find(c => c.key === 'udca_trial_duration')!.evidence_summary.match(/PA request \(([^)]+)\)/)?.[1]
    expect(requestDate).toBeTruthy()
    expect(fe.timeline?.find(e => e.label === 'PA Filed')?.date).toBe(requestDate)
  })
})

const MONTH_INDEX: Record<string, string> = {
  Jan: '01', Feb: '02', Mar: '03', Apr: '04', May: '05', Jun: '06',
  Jul: '07', Aug: '08', Sep: '09', Oct: '10', Nov: '11', Dec: '12',
}

/** Parse MM/DD/YYYY, Mon D, YYYY, or YYYY-MM-DD into ISO YYYY-MM-DD without local-TZ drift. */
function normalizeDateToIso(raw: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) return raw
  let y: number
  let m: number
  let d: number
  const slash = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})$/)
  const named = raw.match(/^([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})$/)
  if (slash) {
    m = Number(slash[1])
    d = Number(slash[2])
    y = Number(slash[3])
  } else if (named && MONTH_INDEX[named[1]]) {
    m = Number(MONTH_INDEX[named[1]])
    d = Number(named[2])
    y = Number(named[3])
  } else {
    throw new Error(`Unrecognized timeline date format: "${raw}"`)
  }
  const dt = new Date(Date.UTC(y, m - 1, d))
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) {
    throw new Error(`Invalid calendar date: "${raw}"`)
  }
  return `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

/** Extract determination_date (ISO YYYY-MM-DD) for an anchor from backend/golden_set/seeds.py. */
function seedDeterminationDate(anchorId: string): string {
  const escaped = anchorId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  // Match through the 4-space-indented closing paren so nested AppealHistory(...) does not truncate.
  const block = seedsRaw.match(new RegExp(`["']${escaped}["']\\s*:\\s*AnchorSeed\\([\\s\\S]*?\\n {4}\\),?`))?.[0]
  if (!block) throw new Error(`AnchorSeed block not found for "${anchorId}" in backend/golden_set/seeds.py`)
  const dateMatch = block.match(/determination_date\s*=\s*["'](\d{4}-\d{2}-\d{2})["']/)
  if (!dateMatch) throw new Error(`determination_date not found for "${anchorId}" in backend/golden_set/seeds.py`)
  return dateMatch[1]
}

describe('Denial timeline parity: backend seeds.py determination_date ↔ frontend Denial row', () => {
  for (const { anchorId, frontendKey } of [
    { anchorId: 'livdelzi_cigna_hepatology', frontendKey: 'gilead-livdelzi' },
    { anchorId: 'ozempic_cigna', frontendKey: 'novo-ozempic' },
  ]) {
    it(`dates ${anchorId} (${frontendKey}) Denial timeline row to seeds.py determination_date`, () => {
      const denialDate = scenarios[frontendKey].timeline?.find(e => e.label === 'Denial')?.date
      expect(denialDate).toBeTruthy()
      expect(normalizeDateToIso(denialDate!)).toBe(seedDeterminationDate(anchorId))
    })
  }
})
