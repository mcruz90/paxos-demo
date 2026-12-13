import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { DueBadge } from '../components/ui'
import { type Urgency } from '../types'
import { addDaysIso, deriveCaseDeadline } from './caseDeadlines'
import { DEMO_TODAY } from './demoClock'
import { initialClients, scenarios } from './scenarios'

const EXPECTED_BY_SCENARIO: Record<string, { name: string; deadline: string; urgency: Urgency }> = {
  'novo-ozempic-docgap':    { name: 'Case #PH-3101', deadline: '',                       urgency: 'later' },
  'novo-ozempic-initial':   { name: 'Case #PH-3098', deadline: '',                       urgency: 'later' },
  'novo-ozempic':           { name: 'Case #PH-3102', deadline: 'Appeal by May 8, 2027',  urgency: 'later' },
  'pediatric-esomeprazole': { name: 'Case #PH-4201', deadline: '',                       urgency: 'later' },
  'gilead-livdelzi':        { name: 'Case #PH-2847', deadline: 'Appeal by May 16, 2027', urgency: 'later' },
  'humira-cigna':           { name: 'Case #PH-5177', deadline: 'Appeal by May 19, 2027', urgency: 'later' },
}

describe('initialClients deadlines match expected table and deriveCaseDeadline(scenario, DEMO_TODAY)', () => {
  it('covers every initialClients scenario in EXPECTED_BY_SCENARIO', () => {
    expect(Object.keys(EXPECTED_BY_SCENARIO).sort()).toEqual(initialClients.map(c => c.scenarioId).sort())
  })

  for (const client of initialClients) {
    it(`${client.name} (${client.scenarioId}) matches expected deadline and derived value`, () => {
      const expected = EXPECTED_BY_SCENARIO[client.scenarioId]
      const derived = deriveCaseDeadline(scenarios[client.scenarioId], DEMO_TODAY)
      expect(client.name).toBe(expected.name)
      expect(client.deadline).toBe(expected.deadline)
      expect(client.urgency).toBe(expected.urgency)
      expect(client.deadline).toBe(derived.deadline)
      expect(client.urgency).toBe(derived.urgency)
    })
  }
})

describe('deriveCaseDeadline window, source attribution, and urgency rules', () => {
  const ozempicAppeal = scenarios['novo-ozempic']

  it('cites scenarios_ozempic.ts:97 without ERISA/doc-denial jargon for Ozempic, and labels Livdelzi/Humira as assumed', () => {
    const ozempic = deriveCaseDeadline(ozempicAppeal, DEMO_TODAY)
    expect(ozempic.source).toContain('scenarios_ozempic.ts:97')
    expect(ozempic.source).toContain('180')
    expect(ozempic.source).not.toMatch(/29 CFR|ERISA|doc-denial/i)

    expect(deriveCaseDeadline(scenarios['gilead-livdelzi'], DEMO_TODAY).source).toBe(
      'assumed 180-day window, not stated in the letter',
    )
    expect(deriveCaseDeadline(scenarios['humira-cigna'], DEMO_TODAY).source).toBe(
      'assumed 180-day window, not stated in the letter',
    )
  })

  it('keys appeal windows on the scenario rather than payer substring', () => {
    const synthetic = { ...ozempicAppeal, id: 'unknown-cigna-scenario', plan: 'Cigna Connect 500 PPO' }
    expect(deriveCaseDeadline(synthetic, DEMO_TODAY)).toMatchObject({
      deadline: '', urgency: 'later', dueDateIso: null,
    })
  })

  it('computes today, soon (1..3d), and closed labels from exact day delta', () => {
    const dueIso = deriveCaseDeadline(ozempicAppeal, DEMO_TODAY).dueDateIso!
    expect(deriveCaseDeadline(ozempicAppeal, addDaysIso(dueIso, -3))).toMatchObject({ deadline: 'Due in 3 days', urgency: 'soon' })
    expect(deriveCaseDeadline(ozempicAppeal, addDaysIso(dueIso, -1))).toMatchObject({ deadline: 'Due tomorrow', urgency: 'soon' })
    expect(deriveCaseDeadline(ozempicAppeal, addDaysIso(dueIso, 0))).toMatchObject({ deadline: 'Due today', urgency: 'today' })
    expect(deriveCaseDeadline(ozempicAppeal, addDaysIso(dueIso, 1)).urgency).toBe('today')
    expect(deriveCaseDeadline(ozempicAppeal, addDaysIso(dueIso, 1)).deadline).toMatch(/^Window closed /)
  })

  it('returns no deadline for unfiled initial_pa and scenarios without a stated window', () => {
    expect(deriveCaseDeadline(scenarios['novo-ozempic-initial'], DEMO_TODAY)).toMatchObject({
      deadline: '', urgency: 'later', dueDateIso: null,
    })
    expect(deriveCaseDeadline(scenarios['pediatric-esomeprazole'], DEMO_TODAY)).toMatchObject({
      deadline: '', urgency: 'later', dueDateIso: null,
    })
  })
})

describe('DueBadge', () => {
  it('renders nothing when deadline is empty and renders label + title when present', () => {
    expect(renderToStaticMarkup(createElement(DueBadge, { deadline: '', urgency: 'later' }))).toBe('')
    const html = renderToStaticMarkup(
      createElement(DueBadge, {
        deadline: 'Appeal by May 16, 2027',
        urgency: 'later',
        title: 'assumed 180-day window, not stated in the letter',
      }),
    )
    expect(html).toContain('Appeal by May 16, 2027')
    expect(html).toContain('assumed 180-day window, not stated in the letter')
  })
})
