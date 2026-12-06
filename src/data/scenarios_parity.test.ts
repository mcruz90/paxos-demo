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
  let y: number
  let m: number
  let d: number
  const iso = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  const slash = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})$/)
  const named = raw.match(/^([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})$/)
  if (iso) {
    y = Number(iso[1])
    m = Number(iso[2])
    d = Number(iso[3])
  } else if (slash) {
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

interface PyToken {
  kind: 'ident' | 'string' | 'punct'
  value: string
  line: number
  col: number
}

interface NestingDepth {
  paren: number
  bracket: number
  brace: number
}

const isFlatDepth = (d: NestingDepth): boolean =>
  d.paren === 0 && d.bracket === 0 && d.brace === 0

function updateNesting(tok: PyToken, depth: NestingDepth): void {
  if (tok.kind !== 'punct') return
  if (tok.value === '(') depth.paren++
  else if (tok.value === ')') depth.paren--
  else if (tok.value === '[') depth.bracket++
  else if (tok.value === ']') depth.bracket--
  else if (tok.value === '{') depth.brace++
  else if (tok.value === '}') depth.brace--
}

function readPythonString(
  src: string,
  quoteStart: number,
  startLine: number,
  startLineStart: number,
): { value: string; nextIndex: number; line: number; lineStart: number } {
  const quoteChar = src[quoteStart]
  const isTriple = src.startsWith(quoteChar.repeat(3), quoteStart)
  const delim = isTriple ? quoteChar.repeat(3) : quoteChar
  let i = quoteStart + delim.length
  let line = startLine
  let lineStart = startLineStart
  let value = ''

  while (i < src.length) {
    if (src.startsWith(delim, i)) {
      return { value, nextIndex: i + delim.length, line, lineStart }
    }
    if (src[i] === '\\') {
      if (i + 1 >= src.length) throw new Error(`Unterminated Python string escape at line ${line}`)
      if (src[i + 1] === '\n') {
        i += 2
        line++
        lineStart = i
        continue
      }
      value += src[i] + src[i + 1]
      i += 2
      continue
    }
    if (!isTriple && src[i] === '\n') {
      throw new Error(`Unterminated Python string literal at line ${line}`)
    }
    if (src[i] === '\n') {
      value += '\n'
      i++
      line++
      lineStart = i
      continue
    }
    value += src[i]
    i++
  }
  throw new Error(`Unterminated Python string literal starting at line ${startLine}`)
}

/** Lex Python source into tokens, ignoring # comments only outside string literals. */
function tokenizePython(source: string): PyToken[] {
  const src = source.replace(/\r\n?/g, '\n')
  const tokens: PyToken[] = []
  let i = 0
  let line = 1
  let lineStart = 0

  while (i < src.length) {
    const ch = src[i]
    if (ch === '\n') {
      i++
      line++
      lineStart = i
      continue
    }
    if (ch === ' ' || ch === '\t') {
      i++
      continue
    }
    if (ch === '\\' && src[i + 1] === '\n') {
      i += 2
      line++
      lineStart = i
      continue
    }
    if (ch === '#') {
      while (i < src.length && src[i] !== '\n') i++
      continue
    }
    const col = i - lineStart
    if (ch === '"' || ch === "'") {
      const parsed = readPythonString(src, i, line, lineStart)
      tokens.push({ kind: 'string', value: parsed.value, line, col })
      i = parsed.nextIndex
      line = parsed.line
      lineStart = parsed.lineStart
      continue
    }
    if (/[A-Za-z_]/.test(ch)) {
      const match = src.slice(i).match(/^[A-Za-z_][A-Za-z0-9_]*/)![0]
      const after = i + match.length
      if (/^(?:[furb]|fr|rf|br|rb)$/i.test(match) && (src[after] === '"' || src[after] === "'")) {
        const parsed = readPythonString(src, after, line, lineStart)
        tokens.push({ kind: 'string', value: parsed.value, line, col })
        i = parsed.nextIndex
        line = parsed.line
        lineStart = parsed.lineStart
      } else {
        tokens.push({ kind: 'ident', value: match, line, col })
        i = after
      }
      continue
    }
    tokens.push({ kind: 'punct', value: ch, line, col })
    i++
  }
  return tokens
}

function validateIsoDate(raw: string, context: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    throw new Error(`Expected ISO YYYY-MM-DD date in ${context}, got "${raw}"`)
  }
  return normalizeDateToIso(raw)
}

/** Extract a top-level string-literal keyword argument from a Python call starting at `(`. */
function extractDirectKeywordStringArg(
  tokens: PyToken[],
  openParenIdx: number,
  kwargName: string,
  contextLabel: string,
): string | null {
  const depth: NestingDepth = { paren: 1, bracket: 0, brace: 0 }
  let atArgStart = true
  let found: string | null = null

  for (let k = openParenIdx + 1; k < tokens.length; k++) {
    const t = tokens[k]
    if (t.kind === 'punct' && t.value === ')' && depth.paren === 1 && depth.bracket === 0 && depth.brace === 0) {
      return found
    }
    if (atArgStart && depth.paren === 1 && depth.bracket === 0 && depth.brace === 0) {
      if (t.kind === 'ident' && t.value === kwargName && tokens[k + 1]?.kind === 'punct' && tokens[k + 1].value === '=') {
        const valTok = tokens[k + 2]
        const afterTok = tokens[k + 3]
        if (valTok?.kind !== 'string' || !afterTok || afterTok.kind !== 'punct' || (afterTok.value !== ',' && afterTok.value !== ')')) {
          throw new Error(`Unsupported ${kwargName} expression in ${contextLabel}`)
        }
        if (found !== null) {
          throw new Error(`Duplicate ${kwargName} keyword argument in ${contextLabel}`)
        }
        found = valTok.value
      }
      atArgStart = false
    } else if (t.kind === 'punct' && t.value === ',' && depth.paren === 1 && depth.bracket === 0 && depth.brace === 0) {
      atArgStart = true
    }
    updateNesting(t, depth)
  }
  throw new Error(`Unterminated call in ${contextLabel}`)
}

function findClassBodyStart(tokens: PyToken[], className: string): { classCol: number; colonIdx: number } | null {
  const depth: NestingDepth = { paren: 0, bracket: 0, brace: 0 }
  for (let i = 0; i < tokens.length; i++) {
    const isMatch =
      isFlatDepth(depth) &&
      tokens[i].kind === 'ident' &&
      tokens[i].value === 'class' &&
      tokens[i + 1]?.kind === 'ident' &&
      tokens[i + 1].value === className
    if (!isMatch) {
      updateNesting(tokens[i], depth)
      continue
    }
    let j = i + 2
    let headerParen = 0
    while (j < tokens.length) {
      const jt = tokens[j]
      if (jt.kind === 'punct' && jt.value === '(') headerParen++
      else if (jt.kind === 'punct' && jt.value === ')') headerParen--
      else if (jt.kind === 'punct' && jt.value === ':' && headerParen === 0) {
        return { classCol: tokens[i].col, colonIdx: j }
      }
      j++
    }
    return null
  }
  return null
}

function readFieldDefaultString(tokens: PyToken[], fieldIdx: number, contextLabel: string): string | null {
  let m = fieldIdx + 1
  if (tokens[m]?.kind === 'punct' && tokens[m].value === ':') {
    m++
    const annDepth: NestingDepth = { paren: 0, bracket: 0, brace: 0 }
    let annPrevLine = tokens[fieldIdx].line
    while (m < tokens.length) {
      const mt = tokens[m]
      const atBoundary = mt.line > annPrevLine || (mt.kind === 'punct' && (mt.value === '=' || mt.value === ';'))
      if (isFlatDepth(annDepth) && atBoundary) break
      updateNesting(mt, annDepth)
      annPrevLine = mt.line
      m++
    }
  }
  if (tokens[m]?.kind !== 'punct' || tokens[m].value !== '=') return null

  const valTok = tokens[m + 1]
  const afterTok = tokens[m + 2]
  if (valTok?.kind === 'ident' && valTok.value === 'field' && afterTok?.kind === 'punct' && afterTok.value === '(') {
    const defaultArg = extractDirectKeywordStringArg(tokens, m + 2, 'default', contextLabel)
    if (!defaultArg) throw new Error(`${contextLabel} field() missing string default`)
    return defaultArg
  }
  if (valTok?.kind !== 'string') {
    throw new Error(`${contextLabel} default must be an ISO YYYY-MM-DD string literal`)
  }
  const endsStmt = !afterTok || afterTok.line > valTok.line || (afterTok.kind === 'punct' && afterTok.value === ';')
  if (!endsStmt) {
    throw new Error(`${contextLabel} default must be an ISO YYYY-MM-DD string literal`)
  }
  return valTok.value
}

/** Parse AnchorSeed.determination_date default from the AnchorSeed dataclass definition. */
function parseAnchorSeedDefaultDeterminationDate(tokens: PyToken[]): string {
  const cls = findClassBodyStart(tokens, 'AnchorSeed')
  if (!cls) throw new Error('AnchorSeed class definition not found in backend/golden_set/seeds.py')

  const depth: NestingDepth = { paren: 0, bracket: 0, brace: 0 }
  let prevLine = tokens[cls.colonIdx].line
  let atStmtStart = true
  for (let k = cls.colonIdx + 1; k < tokens.length; k++) {
    const t = tokens[k]
    if (isFlatDepth(depth) && t.col <= cls.classCol) break
    if (isFlatDepth(depth) && t.line > prevLine) atStmtStart = true

    if (atStmtStart && isFlatDepth(depth) && t.kind === 'ident' && t.value === 'determination_date') {
      const value = readFieldDefaultString(tokens, k, 'AnchorSeed.determination_date')
      if (value !== null) return validateIsoDate(value, 'AnchorSeed.determination_date default')
    }
    atStmtStart = t.kind === 'punct' && t.value === ';'
    updateNesting(t, depth)
    prevLine = t.line
  }
  throw new Error('AnchorSeed default determination_date not found in backend/golden_set/seeds.py')
}

/** Extract effective determination_date (ISO YYYY-MM-DD) for an anchor from backend/golden_set/seeds.py. */
function seedDeterminationDate(anchorId: string, source = seedsRaw): string {
  const tokens = tokenizePython(source)
  const depth: NestingDepth = { paren: 0, bracket: 0, brace: 0 }
  let openParenIdx = -1

  for (let i = 0; i < tokens.length; i++) {
    if (
      depth.paren === 0 &&
      depth.bracket === 0 &&
      depth.brace <= 1 &&
      tokens[i].kind === 'string' &&
      tokens[i].value === anchorId &&
      tokens[i + 1]?.kind === 'punct' &&
      tokens[i + 1].value === ':' &&
      tokens[i + 2]?.kind === 'ident' &&
      tokens[i + 2].value === 'AnchorSeed' &&
      tokens[i + 3]?.kind === 'punct' &&
      tokens[i + 3].value === '('
    ) {
      if (openParenIdx !== -1) {
        throw new Error(`Duplicate AnchorSeed call for "${anchorId}" in backend/golden_set/seeds.py`)
      }
      openParenIdx = i + 3
    }
    updateNesting(tokens[i], depth)
  }

  if (openParenIdx === -1) {
    throw new Error(`AnchorSeed call not found for "${anchorId}" in backend/golden_set/seeds.py`)
  }
  const override = extractDirectKeywordStringArg(tokens, openParenIdx, 'determination_date', `AnchorSeed("${anchorId}")`)
  const rawDate = override ?? parseAnchorSeedDefaultDeterminationDate(tokens)
  return validateIsoDate(rawDate, `AnchorSeed("${anchorId}") determination_date`)
}

function commentOutSeedDeterminationDate(source: string, anchorId: string, activeDate: string): string {
  const escapedId = anchorId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const escapedDate = activeDate.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const anchorLine = new RegExp(
    `(["']${escapedId}["']\\s*:\\s*AnchorSeed\\((?:(?!\\r?\\n {4}\\))[\\s\\S])*?)([ \\t]*)(determination_date\\s*=\\s*["']${escapedDate}["'])`,
  )
  expect(source).toMatch(anchorLine)
  return source.replace(anchorLine, '$1$2# $3')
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

    it(`falls back to AnchorSeed default when ${anchorId} determination_date is commented out`, () => {
      const activeDate = seedDeterminationDate(anchorId)
      const commentedSeeds = commentOutSeedDeterminationDate(seedsRaw, anchorId, activeDate)
      expect(seedDeterminationDate(anchorId, commentedSeeds)).toBe('2024-03-14')
      const denialDate = scenarios[frontendKey].timeline?.find(e => e.label === 'Denial')?.date
      expect(normalizeDateToIso(denialDate!)).not.toBe(seedDeterminationDate(anchorId, commentedSeeds))
    })
  }

  it('ignores # comments, # inside string literals, and nested call kwargs', () => {
    const livdelziDefaulted = commentOutSeedDeterminationDate(seedsRaw, 'livdelzi_cigna_hepatology', '2026-11-17')
      .replace(
        'diagnosis="Primary Biliary Cholangitis",',
        'diagnosis="Primary # determination_date=\'2099-01-01\' Biliary Cholangitis",',
      )
      .replace(
        'prescription_date="2026-10-22",',
        'prescription_date="2026-10-22",  # determination_date="2099-01-02"\n        history=AppealHistory(appeal_date=date(2026, 11, 3), determination_date="2099-01-03", upheld_date=date(2026, 11, 13), peer_to_peer_offered=True),',
      )
    expect(seedDeterminationDate('livdelzi_cigna_hepatology', livdelziDefaulted)).toBe('2024-03-14')
  })

  it('reads the fallback determination_date from the AnchorSeed dataclass definition', () => {
    const customDefault = commentOutSeedDeterminationDate(seedsRaw, 'livdelzi_cigna_hepatology', '2026-11-17').replace(
      'determination_date: str = "2024-03-14"',
      '# determination_date: str = "2099-01-01"\n    determination_date: str = "2025-05-06"',
    )
    expect(seedDeterminationDate('livdelzi_cigna_hepatology', customDefault)).toBe('2025-05-06')
  })

  it('fails closed on missing AnchorSeed calls or non-literal determination_date overrides', () => {
    expect(() => seedDeterminationDate('missing_anchor')).toThrow(/AnchorSeed call not found/)
    const nonLiteral = seedsRaw.replace('determination_date="2026-11-17"', 'determination_date=DEFAULT_DATE')
    expect(() => seedDeterminationDate('livdelzi_cigna_hepatology', nonLiteral)).toThrow(/Unsupported determination_date/)
  })
})
