import { describe, expect, it, vi } from 'vitest'
import type { CaseAttachment, DiscoveryResults, FullTextResult } from '../../lib/wire'
import type { DiscoveryApiDeps } from './caseDiscovery'
import {
  bindDiscoveryTarget,
  createDiscoveryCache,
  selectVisibleDiscoverySnapshot,
  syncDiscoveryRevision,
  type DiscoverySnapshot,
} from './caseDiscoveryCache'
import { buildDiscoveryRailProps, createSessionDiscoveryCache } from './useCaseDiscovery'

const CASE_A = '11111111-2222-4333-8444-555555555555'
const CASE_B = '99999999-8888-4777-8666-555555555555'
const KEY_A = `PT-A:${CASE_A}`
const KEY_B = `PT-B:${CASE_B}`
const SHA = 'a'.repeat(64)

function makeItem(tag: string): FullTextResult {
  return {
    availability: 'full_text', category: 'clinical_note', content_sha256: SHA,
    start: 0, end: 10, excerpt: `${tag} excerpt`, result_id: `res-${tag}`,
    source_id: `src-${tag}`, source_version_id: `v-${tag}`, title: `${tag} title`,
  }
}

const RESULTS_A: DiscoveryResults = { query_id: 'qa', query: 'alpha', revision: 1, items: [makeItem('A')] }
const RESULTS_B: DiscoveryResults = { query_id: 'qb', query: 'beta', revision: 1, items: [makeItem('B')] }
const ATT_A: CaseAttachment = { attachment_id: 'att-a', actor_id: 'dr.a', attached_at: '2026-12-01T00:00:00Z', item: makeItem('A'), role: 'patient_evidence' }

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(res => { resolve = res })
  return { promise, resolve }
}

function makeApi(overrides: Partial<DiscoveryApiDeps> = {}): DiscoveryApiDeps {
  return {
    searchCaseDiscovery: vi.fn(async p => (p === 'PT-A' ? RESULTS_A : RESULTS_B)),
    listCaseAttachments: vi.fn(async () => []),
    attachDiscoveryResult: vi.fn(async () => ATT_A),
    removeCaseAttachment: vi.fn(async () => ATT_A),
    ...overrides,
  }
}

describe('B1 review fix 3: bindDiscoveryTarget A->B and B->A before cleanup', () => {
  it('isolates A->B switch when Case A reply arrives before cleanupA runs', async () => {
    const searchA = deferred<DiscoveryResults>()
    const cache = createDiscoveryCache({
      api: makeApi({ searchCaseDiscovery: vi.fn(p => (p === 'PT-A' ? searchA.promise : Promise.resolve(RESULTS_B))) }),
    })
    let snapshot: DiscoverySnapshot = { cache, state: cache.peekState(KEY_A, 1), query: '' }
    const cleanupA = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => { snapshot = s })

    const pSearchA = cache.getController('PT-A', CASE_A).search('alpha')
    searchA.resolve(RESULTS_A)
    await pSearchA

    expect(snapshot.state.caseKey).toBe(KEY_A)
    expect(selectVisibleDiscoverySnapshot(snapshot, KEY_B, cache, 1).state).toMatchObject({ caseKey: KEY_B, results: null })

    cleanupA()
    const cleanupB = bindDiscoveryTarget(cache, { patientRef: 'PT-B', caseId: CASE_B, revision: 1 }, s => { snapshot = s })
    expect(cache.getActiveKey()).toBe(KEY_B)
    expect(snapshot.state).toMatchObject({ caseKey: KEY_B, results: null })
    cleanupB()
  })

  it('isolates B->A switch when B or A replies before cleanupB runs', async () => {
    const searchA = deferred<DiscoveryResults>()
    const searchB = deferred<DiscoveryResults>()
    const cache = createDiscoveryCache({
      api: makeApi({ searchCaseDiscovery: vi.fn(p => (p === 'PT-A' ? searchA.promise : searchB.promise)) }),
    })
    let snapshot: DiscoverySnapshot = { cache, state: cache.peekState(KEY_A, 1), query: '' }
    const cleanupA = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => { snapshot = s })
    const pA = cache.getController('PT-A', CASE_A).search('alpha')
    cleanupA()

    const cleanupB = bindDiscoveryTarget(cache, { patientRef: 'PT-B', caseId: CASE_B, revision: 1 }, s => { snapshot = s })
    const pB = cache.getController('PT-B', CASE_B).search('beta')
    searchB.resolve(RESULTS_B)
    searchA.resolve(RESULTS_A)
    await Promise.all([pA, pB])

    expect(snapshot.state.caseKey).toBe(KEY_B)
    expect(selectVisibleDiscoverySnapshot(snapshot, KEY_A, cache, 1).state).toMatchObject({ caseKey: KEY_A, results: RESULTS_A })

    cleanupB()
    const cleanupA2 = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => { snapshot = s })
    expect(snapshot.state).toMatchObject({ caseKey: KEY_A, results: RESULTS_A })
    cleanupA2()
  })
})

describe('B1 review fix 3: StrictMode double-invoke and deactivateIfActive', () => {
  it('deduplicates StrictMode double-invoke loadAttachments and emits result once', async () => {
    const loadA = deferred<CaseAttachment[]>()
    const listMock = vi.fn(() => loadA.promise)
    const cache = createDiscoveryCache({ api: makeApi({ listCaseAttachments: listMock }) })
    const published: DiscoverySnapshot[] = []

    const cleanup1 = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => published.push(s))
    cleanup1()
    const cleanup2 = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => published.push(s))

    expect(listMock).toHaveBeenCalledTimes(1)
    const countBeforeResolve = published.length
    loadA.resolve([ATT_A])
    await Promise.resolve()

    expect(published.slice(countBeforeResolve)).toHaveLength(1)
    expect(published[published.length - 1].state.attachments).toEqual([ATT_A])
    cleanup2()
  })

  it('ignores stale deactivateIfActive after B becomes active and clears when active key matches', () => {
    const cache = createDiscoveryCache({ api: makeApi() })
    const published: DiscoverySnapshot[] = []
    const cleanupA = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => published.push(s))
    const cleanupB = bindDiscoveryTarget(cache, { patientRef: 'PT-B', caseId: CASE_B, revision: 1 }, s => published.push(s))

    cleanupA()
    expect(cache.getActiveKey()).toBe(KEY_B)
    cleanupB()
    expect(cache.getActiveKey()).toBe('')

    const cleanupNull = bindDiscoveryTarget(cache, null, s => published.push(s))
    expect(cache.getActiveKey()).toBe('')
    expect(published[published.length - 1]?.state.caseKey).toBe('')
    cleanupNull()
  })
})

describe('B1 review fix 3: CSRF change, setRevision, and setLocalQuery', () => {
  it('replaces cache on CSRF token rotation and blocks late old-session notifications', async () => {
    const searchOld = deferred<DiscoveryResults>()
    const searchMock = vi.fn((_p: string, _c: string, _b: unknown, opts?: { csrfToken?: string }) =>
      opts?.csrfToken === 'csrf-1' ? searchOld.promise : Promise.resolve(RESULTS_B),
    )
    const apiDeps = makeApi({ searchCaseDiscovery: searchMock })
    const cache1 = createSessionDiscoveryCache({ getCsrfToken: () => 'csrf-1', getOnExpire: () => undefined, apiDeps })
    let snapshot: DiscoverySnapshot = { cache: cache1, state: cache1.peekState(KEY_A, 1), query: '' }
    const cleanup1 = bindDiscoveryTarget(cache1, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => { snapshot = s })
    const pOld = cache1.getController('PT-A', CASE_A).search('alpha')

    const cache2 = createSessionDiscoveryCache({ getCsrfToken: () => 'csrf-2', getOnExpire: () => undefined, apiDeps })
    expect(selectVisibleDiscoverySnapshot(snapshot, KEY_A, cache2, 1).cache).toBe(cache2)
    cleanup1()
    cache1.clear()

    const cleanup2 = bindDiscoveryTarget(cache2, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => { snapshot = s })
    searchOld.resolve(RESULTS_A)
    await pOld
    expect(snapshot.cache).toBe(cache2)
    expect(snapshot.state.results).toBeNull()

    await cache2.getController('PT-A', CASE_A).search('beta')
    expect(searchMock.mock.calls[1]?.[3]).toEqual({ csrfToken: 'csrf-2' })
    cleanup2()
  })
})

describe('B1 review fix 3: setRevision and setLocalQuery', () => {
  it('applies setRevision monotonically and updates query via setLocalQuery', async () => {
    const cache = createDiscoveryCache({ api: makeApi() })
    let snapshot: DiscoverySnapshot = { cache, state: cache.peekState(KEY_A, 1), query: '' }
    const cleanup = bindDiscoveryTarget(cache, { patientRef: 'PT-A', caseId: CASE_A, revision: 1 }, s => { snapshot = s })
    await cache.getController('PT-A', CASE_A).search('alpha')

    syncDiscoveryRevision(cache, KEY_A, 2)
    expect(snapshot.state).toMatchObject({ revision: 2, staleQuery: true })
    syncDiscoveryRevision(cache, KEY_A, 1)
    expect(snapshot.state.revision).toBe(2)

    const rail = buildDiscoveryRailProps({
      activeKey: KEY_A, patientRef: 'PT-A', caseId: CASE_A, visibleState: snapshot.state,
      visibleQuery: snapshot.query, assessmentRevision: 2, cache,
      publish: s => { snapshot = s },
    })
    rail.setQueryInput('pantoprazole')
    expect(cache.getQueryInput(KEY_A)).toBe('pantoprazole')
    expect(snapshot.query).toBe('pantoprazole')
    expect(snapshot.state.results).toEqual(RESULTS_A)
    cleanup()
  })
})
