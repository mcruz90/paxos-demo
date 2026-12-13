import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { DueBadge } from '../components/ui'
import { deriveCaseDeadline } from './caseDeadlines'
import { DEMO_TODAY } from './demoClock'
import { initialClients, scenarios } from './scenarios'

describe('initialClients deadlines match deriveCaseDeadline(scenario, DEMO_TODAY)', () => {
  for (const client of initialClients) {
    it(`${client.name} (${client.scenarioId}) derives deadline and urgency from scenario dates`, () => {
      const derived = deriveCaseDeadline(scenarios[client.scenarioId], DEMO_TODAY)
      expect(client.deadline).toBe(derived.deadline)
      expect(client.urgency).toBe(derived.urgency)
    })
  }
})

describe('deriveCaseDeadline window and urgency rules', () => {
  const ozempicAppeal = scenarios['novo-ozempic']

  it('derives Appeal by <date> with later urgency when >3 days remain', () => {
    const out = deriveCaseDeadline(ozempicAppeal, 'Nov 15, 2026')
    expect(out.eventLabel).toBe('Denial')
    expect(out.windowDays).toBe(180)
    expect(out.dueDateIso).toBeTruthy()
    expect(out.deadline).toMatch(/^Appeal by /)
    expect(out.urgency).toBe('later')
  })

  it('computes today, soon (1..3d), and closed labels from exact day delta', () => {
    const base = deriveCaseDeadline(ozempicAppeal, 'Nov 15, 2026')
    const dueIso = base.dueDateIso!
    const [y, m, d] = dueIso.split('-').map(Number)
    const shift = (delta: number) => {
      const dt = new Date(Date.UTC(y, m - 1, d + delta))
      return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, '0')}-${String(dt.getUTCDate()).padStart(2, '0')}`
    }
    expect(deriveCaseDeadline(ozempicAppeal, shift(-3))).toMatchObject({ deadline: 'Due in 3 days', urgency: 'soon' })
    expect(deriveCaseDeadline(ozempicAppeal, shift(-1))).toMatchObject({ deadline: 'Due tomorrow', urgency: 'soon' })
    expect(deriveCaseDeadline(ozempicAppeal, shift(0))).toMatchObject({ deadline: 'Due today', urgency: 'today' })
    expect(deriveCaseDeadline(ozempicAppeal, shift(1)).urgency).toBe('today')
    expect(deriveCaseDeadline(ozempicAppeal, shift(1)).deadline).toMatch(/^Window closed /)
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
  it('renders nothing when deadline is empty and renders label when present', () => {
    expect(renderToStaticMarkup(createElement(DueBadge, { deadline: '', urgency: 'later' }))).toBe('')
    expect(renderToStaticMarkup(createElement(DueBadge, { deadline: 'Appeal by May 8, 2027', urgency: 'later' }))).toContain('Appeal by May 8, 2027')
  })
})
