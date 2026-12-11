import { createElement, type ReactElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { buildManifest } from '../../capabilities'
import { initialClients } from '../../data/scenarios'
import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import { PortfolioShellSlot } from '../AppShell'
import { assessmentCacheKey, mergeCasePages, readRawHoldReason, summarizeLiveAssessment } from './liveCaseQueue'
import { LiveCaseQueueView } from './LiveCaseQueueView'
import { LiveCaseWorkspace } from './LiveCaseWorkspace'

interface HookRunner {
  useState: <T>(init: T | (() => T)) => [T, (next: T | ((prev: T) => T)) => void]
  useRef: <T>(init: T) => { current: T }
  useCallback: <T>(fn: T, deps: unknown[]) => T
  useMemo: <T>(fn: () => T, deps: unknown[]) => T
  useEffect: (fn: () => void | (() => void), deps?: unknown[]) => void
}

const hookDriver = vi.hoisted(() => ({ active: null as HookRunner | null }))

vi.mock('react', async () => {
  const actual = await vi.importActual<typeof import('react')>('react')
  return {
    ...actual,
    useState: (init: unknown) => (hookDriver.active ? hookDriver.active.useState(init) : actual.useState(init as never)),
    useRef: (init: unknown) => (hookDriver.active ? hookDriver.active.useRef(init) : actual.useRef(init)),
    useCallback: (fn: unknown, deps: unknown[]) =>
      hookDriver.active ? hookDriver.active.useCallback(fn, deps) : actual.useCallback(fn as never, deps),
    useMemo: (fn: () => unknown, deps: unknown[]) =>
      hookDriver.active ? hookDriver.active.useMemo(fn, deps) : actual.useMemo(fn, deps),
    useEffect: (fn: () => void | (() => void), deps?: unknown[]) =>
      hookDriver.active ? hookDriver.active.useEffect(fn, deps) : actual.useEffect(fn, deps),
  }
})

const SHA = 'a'.repeat(64)
const LIVE_CASE_1 = '90010000-0000-4000-8000-000000000001'
const LIVE_CASE_2 = '90020000-0000-4000-8000-000000000002'
const FIXTURE_MARKERS = initialClients
  .flatMap(c => [c.patientDisplayName, c.patientRef, c.name])
  .filter((s): s is string => !!s)

const BASE_ASSESSMENT: CaseAssessment = {
  revision: 1, ready: false, pathway: null, blockers: ['sources'], policy_sha256: SHA, age_years: 7,
  next_action: 'Attach documented patient records to assess eligibility.',
  findings: [{
    criterion_id: 'diagnosis', requirement: 'Diagnosis compatible with pediatric GERD policy.',
    status: 'missing', next_action: 'Document confirmed GERD diagnosis.', evidence: [],
  }],
}

const flush = () => new Promise<void>(r => setTimeout(r, 0))
const noop = () => {}
const depsChanged = (a?: unknown[], b?: unknown[]) => !a || !b || a.length !== b.length || a.some((v, i) => !Object.is(v, b[i]))

function createHookRunner(onStateUpdate: () => void) {
  const slots: unknown[] = []
  const pending: Array<{ slot: number; fn: () => void | (() => void) }> = []
  let cursor = 0
  const runner: HookRunner = {
    useState: init => {
      const i = cursor++
      if (!(i in slots)) slots[i] = typeof init === 'function' ? (init as () => unknown)() : init
      const set = (next: unknown) => {
        const val = typeof next === 'function' ? (next as (p: unknown) => unknown)(slots[i]) : next
        if (!Object.is(slots[i], val)) { slots[i] = val; onStateUpdate() }
      }
      return [slots[i] as never, set as never]
    },
    useRef: init => { const i = cursor++; return (slots[i] ??= { current: init }) as { current: never } },
    useMemo: (fn, deps) => {
      const i = cursor++
      const prev = slots[i] as { value: unknown; deps: unknown[] } | undefined
      if (!prev || depsChanged(prev.deps, deps)) slots[i] = { value: fn(), deps }
      return (slots[i] as { value: never }).value
    },
    useCallback: (fn, deps) => runner.useMemo(() => fn, deps),
    useEffect: (fn, deps) => {
      const i = cursor++
      const prev = slots[i] as { deps?: unknown[] } | undefined
      if (!prev || depsChanged(prev.deps, deps)) { slots[i] = { deps }; pending.push({ slot: i, fn }) }
    },
  }
  return { runner, reset: () => { cursor = 0 }, drain: () => pending.splice(0) }
}

function mountComponent<P>(Component: (props: P) => ReactElement, props: P) {
  const cleanups = new Map<number, (() => void) | void>()
  let [rendering, dirty, unmounted, scheduled] = [false, false, false, false]
  let element!: ReactElement
  const hooks = createHookRunner(() => {
    if (unmounted) return
    dirty = true
    if (!rendering && !scheduled) {
      scheduled = true
      queueMicrotask(() => { scheduled = false; if (!unmounted) render() })
    }
  })
  const render = () => {
    for (let pass = 0; pass < 10; pass++) {
      hooks.reset(); dirty = false; rendering = true
      try { hookDriver.active = hooks.runner; element = Component(props) } finally { hookDriver.active = null; rendering = false }
      for (const eff of hooks.drain()) { cleanups.get(eff.slot)?.(); cleanups.set(eff.slot, eff.fn()) }
      if (!dirty) break
    }
  }
  render()
  return {
    getElement: () => element,
    renderHtml: () => renderToStaticMarkup(element),
    unmount: () => { unmounted = true; for (const fn of cleanups.values()) fn?.(); cleanups.clear() },
  }
}

function makeLiveBackendFetch() {
  const requests: Array<{ url: string; method: string; credentials?: RequestCredentials }> = []
  const item1: CaseListItem = { case_id: LIVE_CASE_1, patient_ref: 'PT-9001', revision: 1, created_at: '2026-12-01T10:00:00Z' }
  const item2: CaseListItem = { case_id: LIVE_CASE_2, patient_ref: 'PT-9002', revision: 2, created_at: '2026-12-01T09:00:00Z' }
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    requests.push({ url, method: init?.method ?? 'GET', credentials: init?.credentials })
    if (url.startsWith('/api/cases?limit=20&cursor=cur-2')) {
      return new Response(JSON.stringify({ cases: [item2], next_cursor: null }), { status: 200 })
    }
    if (url.startsWith('/api/cases')) return new Response(JSON.stringify({ cases: [item1], next_cursor: 'cur-2' }), { status: 200 })
    if (url.endsWith('/attachments')) return new Response('[]', { status: 200 })
    const match = url.match(/^\/api\/patients\/([^/]+)\/cases\/[^/]+\/assessment$/)
    if (match) return new Response(JSON.stringify({ ...BASE_ASSESSMENT, next_action: `Backend action for ${match[1]}` }), { status: 200 })
    return new Response(JSON.stringify({ detail: `Unexpected route ${url}` }), { status: 404 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return { requests, item1 }
}

afterEach(() => { hookDriver.active = null; vi.unstubAllGlobals() })

describe('liveCaseQueue pure helpers', () => {
  it('merges pages idempotently by case_id preserving order', () => {
    const a: CaseListItem = { case_id: 'c1', patient_ref: 'PT-1', revision: 1, created_at: '2026-12-01T10:00:00Z' }
    const b: CaseListItem = { case_id: 'c2', patient_ref: 'PT-2', revision: 1, created_at: '2026-12-01T09:00:00Z' }
    const bUpdated: CaseListItem = { case_id: 'c2', patient_ref: 'PT-2', revision: 2, created_at: '2026-12-01T09:00:00Z' }
    const c: CaseListItem = { case_id: 'c3', patient_ref: 'PT-3', revision: 1, created_at: '2026-12-01T08:00:00Z' }
    const merged = mergeCasePages([a, b], [bUpdated, c])
    expect(merged.map(row => `${row.case_id}:r${row.revision}`)).toEqual(['c1:r1', 'c2:r2', 'c3:r1'])
    expect(assessmentCacheKey(bUpdated)).toBe('PT-2:c2:2')
  })

  it('summarizes readiness, blockers, hold notes, and nextAction strictly from /assessment', () => {
    const blocked = summarizeLiveAssessment({
      ...BASE_ASSESSMENT, blockers: ['policy_review', 'sources'],
      dose_review: {
        status: 'staff_review_hold', finding: 'Dose unit requires coordinator verification.',
        next_action: { question: 'Verify prescribed dose units against chart.', suggested_reply: '' },
      } as unknown as CaseAssessment['dose_review'],
      duration_approval: { finding: '28 of 56 days approved.' } as unknown as CaseAssessment['duration_approval'],
    })
    expect(blocked.readinessLabel).toBe('Blocked — review required')
    expect(blocked.blockers).toEqual(['policy_review', 'sources'])
    expect(blocked.holdNotes).toContain('Dose hold (staff_review_hold): Dose unit requires coordinator verification.')
    expect(blocked.holdNotes).toContain('Duration approval: 28 of 56 days approved.')
    expect(blocked.nextAction).toBe('Verify prescribed dose units against chart.')
    expect(blocked.metCount).toBe(0)
    expect(blocked.totalCount).toBe(1)

    const noPa = summarizeLiveAssessment({
      ...BASE_ASSESSMENT, ready: false, pathway: 'no_pa_required', blockers: [], next_action: 'Ask payer to reprocess claim.',
    })
    expect(noPa.readinessLabel).toBe('No PA required for this request')
    expect(noPa.nextAction).toBe('Ask payer to reprocess claim.')
  })

  it('passes through unknown pathway strings and optional hold_reason verbatim without crashing (T-35 forward-compat)', () => {
    const t35Shaped = {
      ...BASE_ASSESSMENT, ready: false, pathway: 'exception_request', hold_reason: 'formulary_exclusion',
      blockers: ['policy'], next_action: 'Route as formulary exception request.',
    } as unknown as CaseAssessment
    expect(readRawHoldReason(t35Shaped)).toBe('formulary_exclusion')
    const summary = summarizeLiveAssessment(t35Shaped)
    expect(summary.pathway).toBe('exception_request')
    expect(summary.holdReason).toBe('formulary_exclusion')
    expect(summary.readinessLabel).toBe('Blocked — review required')
    expect(summary.nextAction).toBe('Route as formulary exception request.')

    const unknownPathway = { ...BASE_ASSESSMENT, pathway: 'swallowing_or_feeding_tube' } as unknown as CaseAssessment
    expect(summarizeLiveAssessment(unknownPathway).pathway).toBe('swallowing_or_feeding_tube')
  })
})

describe('W-09 behavioral boundary at LiveCaseQueueView', () => {
  const live = { csrfToken: 'tok', userId: 'reviewer', onLogout: noop, onExpire: noop }

  it('requests /api/cases and /assessment (never /api/reviews/pending) across load, loadMore, refresh, and case open', async () => {
    const { requests, item1 } = makeLiveBackendFetch()
    const mounted = mountComponent(LiveCaseQueueView, { live })
    await flush()

    const boardProps = mounted.getElement().props as {
      onLoadMore: () => void; onRefresh: () => void; onSelectCase: (id: string) => void
    }
    expect(mounted.renderHtml()).toContain('PT-9001')
    boardProps.onLoadMore()
    await flush()
    const afterMoreHtml = mounted.renderHtml()
    expect(afterMoreHtml).toContain('PT-9001')
    expect(afterMoreHtml).toContain('PT-9002')
    for (const marker of FIXTURE_MARKERS) expect(afterMoreHtml).not.toContain(marker)

    boardProps.onRefresh()
    await flush()
    boardProps.onSelectCase(item1.case_id)
    await flush()

    const workspaceEl = mounted.getElement()
    expect(workspaceEl.type).toBe(LiveCaseWorkspace)
    const workspaceMount = mountComponent(LiveCaseWorkspace, workspaceEl.props as Parameters<typeof LiveCaseWorkspace>[0])
    await flush()

    const workspaceHtml = workspaceMount.renderHtml()
    expect(workspaceHtml).toContain('PT-9001')
    expect(workspaceHtml).toContain('Backend action for PT-9001')
    for (const marker of FIXTURE_MARKERS) expect(workspaceHtml).not.toContain(marker)

    expect(requests.map(r => `${r.method} ${r.url}`)).toEqual([
      'GET /api/cases?limit=20',
      `GET /api/patients/PT-9001/cases/${LIVE_CASE_1}/assessment`,
      'GET /api/cases?limit=20&cursor=cur-2',
      `GET /api/patients/PT-9002/cases/${LIVE_CASE_2}/assessment`,
      'GET /api/cases?limit=20',
      `GET /api/patients/PT-9001/cases/${LIVE_CASE_1}/assessment`,
      `GET /api/patients/PT-9001/cases/${LIVE_CASE_1}/assessment`,
      `GET /api/patients/PT-9001/cases/${LIVE_CASE_1}/attachments`,
    ])
    expect(requests.some(r => r.url.includes('/reviews/pending'))).toBe(false)
    expect(requests.every(r => r.credentials === 'include')).toBe(true)
    workspaceMount.unmount()
    mounted.unmount()
  })

  it('never falls back to fixture initialClients when /api/cases returns empty or inside PortfolioShellSlot', async () => {
    const requests: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      requests.push(`${init?.method ?? 'GET'} ${String(input)}`)
      return new Response(JSON.stringify({ cases: [], next_cursor: null }), { status: 200 })
    }))

    const mounted = mountComponent(LiveCaseQueueView, { live })
    await flush()
    const emptyHtml = mounted.renderHtml()
    expect(emptyHtml).toContain('No cases available in your authorized panel.')
    for (const marker of FIXTURE_MARKERS) expect(emptyHtml).not.toContain(marker)
    expect(requests).toEqual(['GET /api/cases?limit=20'])
    mounted.unmount()

    const slotHtml = renderToStaticMarkup(
      createElement(PortfolioShellSlot, {
        live, manifest: buildManifest(true), clients: initialClients,
        onOpenCase: noop, onQuickApprove: noop, onPayerDecision: noop, onUpdateClientStatus: noop,
        onCaseOpenChange: noop, onInspectInBuild: noop, activeScenarioOverride: undefined, queueResetNonce: 0,
      }),
    )
    for (const marker of FIXTURE_MARKERS) expect(slotHtml).not.toContain(marker)
  })
})
