import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { PatientProfile } from '../components/portfolio/PatientProfile'
import { patientForClient } from '../components/portfolio/patient'
import { patientProfiles } from './patients'
import { initialClients, scenarios } from './scenarios'

const client = initialClients.find(c => c.patientRef === 'PT-3102')!
const scenario = scenarios[client.scenarioId]
const profile = patientProfiles['PT-3102']

function utcDay(iso: string): number {
  const [y, m, d] = iso.split('-').map(Number)
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000)
}

const MONTHS: Record<string, string> = {
  Jan: '01', Feb: '02', Mar: '03', Apr: '04', May: '05', Jun: '06',
  Jul: '07', Aug: '08', Sep: '09', Oct: '10', Nov: '11', Dec: '12',
}

function parseNamedDateToIso(raw: string): string {
  const m = raw.match(/^([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})$/)
  if (!m || !MONTHS[m[1]]) throw new Error(`Unrecognized date: ${raw}`)
  return `${m[3]}-${MONTHS[m[1]]}-${m[2].padStart(2, '0')}`
}

const ozempicHistory = profile.paHistory?.find(h => h.drug.toLowerCase().includes('ozempic'))
const requestDateIso = parseNamedDateToIso(ozempicHistory!.filedDate)

describe('PT-3102 (Margaret Vance) profile parity with PR #39 Ozempic story', () => {
  it('records E11.9 since 2019 in agreement with the Ozempic scenario and consult', () => {
    const t2dm = profile.clinical?.diagnoses.find(d => d.code === 'E11.9')
    expect(t2dm).toBeDefined()
    expect(t2dm?.since).toBe('2019')
    expect(scenario.diagnosis).toContain('E11.9')
  })

  it('marks Ozempic medication as ordered Nov 4, 2026, not active, PA denied Nov 9, 2026, appeal pending', () => {
    const ozempicMed = profile.clinical?.medications.find(m => m.name.toLowerCase().includes('ozempic'))
    expect(ozempicMed).toBeDefined()
    expect(ozempicMed?.sig).not.toMatch(/pending PA/i)
    expect(ozempicMed?.sig).toContain('Nov 4, 2026')
    expect(ozempicMed?.sig.toLowerCase()).toContain('not active')
    expect(ozempicMed?.sig).toContain('denied Nov 9, 2026')
    expect(ozempicMed?.sig.toLowerCase()).toContain('appeal pending')
  })

  it('records the initial Ozempic PA (Nov 6, 2026, DEN-77120) as denied rather than approved Jan 3, 2026', () => {
    const ozempicHistory = profile.paHistory?.find(h => h.drug.toLowerCase().includes('ozempic'))
    expect(ozempicHistory).toBeDefined()
    expect(ozempicHistory?.filedDate).toBe('Nov 6, 2026')
    expect(ozempicHistory?.decision).toBe('denied')
    expect(ozempicHistory?.determinationId).toBe('DEN-77120')
    expect(JSON.stringify(profile.paHistory)).not.toContain('Jan 3, 2026')
    expect(JSON.stringify(profile.paHistory)).not.toContain('AUTH-6410882')
  })
})

describe('PT-3102 metformin fills in Aug–Oct 2026 and 90-day PDC arithmetic', () => {
  it('places three 30-day fills in Aug–Oct 2026 before 11/06/2026 so metformin stays active', () => {
    const trials = profile.trials ?? []
    expect(trials.map(t => ({ date: t.date, fhirRef: t.fhirRef }))).toEqual([
      { date: '2026-10-13', fhirRef: 'FHIR-CLAIM-10412' },
      { date: '2026-09-10', fhirRef: 'FHIR-CLAIM-10378' },
      { date: '2026-08-09', fhirRef: 'FHIR-CLAIM-10341' },
    ])
    expect(trials.every(t => t.therapy === 'Metformin 1000 mg' && t.quantity === '60 Tabs' && t.supply === '30d' && t.verified)).toBe(true)
    expect(trials.every(t => t.date >= '2026-08-01' && t.date <= '2026-10-31' && t.date < requestDateIso)).toBe(true)
    expect(utcDay(trials[0].date) + 29).toBeGreaterThanOrEqual(utcDay(requestDateIso))
    for (const stale of ['2026-01-15', '2025-12-14', '2025-11-15', 'FHIR-CLAIM-9948', 'FHIR-CLAIM-9912', 'FHIR-CLAIM-9877']) {
      expect(JSON.stringify(trials)).not.toContain(stale)
    }
  })

  it('matches compliance.pdc (94.4%) to the exact 85/90 covered days through the request date', () => {
    const durationDays = profile.compliance!.durationDays
    const winEnd = utcDay(requestDateIso)
    const winStart = winEnd - (durationDays - 1)
    expect(winEnd - winStart + 1).toBe(durationDays)
    const covered = new Set<number>()
    for (const fill of profile.trials ?? []) {
      const start = utcDay(fill.date)
      for (let d = start; d < start + 30; d++) {
        if (d >= winStart && d <= winEnd) covered.add(d)
      }
    }
    expect(covered.size).toBe(85)
    expect(profile.compliance).toEqual({ pdc: '94.4%', durationDays })
    expect(`${((covered.size / durationDays) * 100).toFixed(1)}%`).toBe(profile.compliance?.pdc)
  })
})

describe('PatientProfile PA history decision styling', () => {
  it('renders denied PA history status without emerald-approved styling in PatientProfile', () => {
    const html = renderToStaticMarkup(
      <PatientProfile
        patient={patientForClient(initialClients, client)}
        scenario={scenario}
        activeScenarioId={client.scenarioId}
        clients={[client]}
        onSelectClient={() => {}}
        onSelectCase={() => {}}
        onBackToQueue={() => {}}
        workspace={<div />}
      />,
    )
    expect(html).not.toMatch(/text-emerald-400[^"]*">denied</)
    expect(html).toMatch(/text-red-300[^"]*">denied</)
  })
})
