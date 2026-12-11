import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { PatientProfile } from '../components/portfolio/PatientProfile'
import { patientForClient } from '../components/portfolio/patient'
import { patientProfiles } from './patients'
import { initialClients, scenarios } from './scenarios'

const client = initialClients.find(c => c.patientRef === 'PT-3102')!
const scenario = scenarios[client.scenarioId]
const profile = patientProfiles['PT-3102']

describe('PT-3102 (Margaret Vance) profile parity with PR #39 Ozempic story', () => {
  it('records E11.9 since 2019 in agreement with the Ozempic scenario and consult', () => {
    const t2dm = profile.clinical?.diagnoses.find(d => d.code === 'E11.9')
    expect(t2dm).toBeDefined()
    expect(t2dm?.since).toBe('2019')
    expect(scenario.diagnosis).toContain('E11.9')
  })

  it('keeps the 90-day metformin dispense history ending 2026-01-15 before the Ozempic timeline', () => {
    const trials = profile.trials ?? []
    expect(trials.length).toBe(3)
    expect(trials[0].date).toBe('2026-01-15')
    expect(trials.every(t => t.therapy.startsWith('Metformin') && t.verified)).toBe(true)
    expect(trials.every(t => t.date < '2026-09-03')).toBe(true)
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
