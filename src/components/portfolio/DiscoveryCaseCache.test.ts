import { describe, expect, it, vi } from 'vitest'
import type { CaseAttachment, DiscoveryResults, FullTextResult } from '../../lib/wire'
import type { DiscoveryApiDeps, DiscoveryState } from './caseDiscovery'
import { createDiscoveryCache, selectVisibleDiscoverySnapshot } from './caseDiscoveryCache'

const CASE_A = '11111111-2222-4333-8444-555555555555'
const CASE_B = '99999999-8888-4777-8666-555555555555'
const KEY_A = `PT-A:${CASE_A}`
const KEY_B = `PT-B:${CASE_B}`
const SHA = 'a'.repeat(64)

function makeItem(id: string, title: string): FullTextResult {
  return {
    availability: 'full_text', category: 'clinical_note', content_sha256: SHA,
    start: 0, end: 12, excerpt: `${title} excerpt`, result_id: id,
    source_id: `${title}-src`, source_version_id: `${title}-v1`, title,
  }
}

const ITEM_A = makeItem('aaaaaaaa-1111-4111-8111-111111111111', 'CaseA-Note')
const ITEM_B = makeItem('bbbbbbbb-2222-4222-8222-222222222222', 'CaseB-Note')
const RESULTS_A: DiscoveryResults = { query_id: 'qa', query: 'alpha', revision: 1, items: [ITEM_A] }
const RESULTS_B: DiscoveryResults = { query_id: 'qb', query: 'beta', revision: 1, items: [ITEM_B] }
const ATT_A: CaseAttachment = { attachment_id: 'att-a', actor_id: 'dr.a', attached_at: '2026-12-01T00:00:00Z', item: ITEM_A, role: 'patient_evidence' }
const ATT_B: CaseAttachment = { attachment_id: 'att-b', actor_id: 'dr.b', attached_at: '2026-12-01T00:00:00Z', item: ITEM_B, role: 'patient_evidence' }

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

describe('FE-01 search persistence across Case A -> B -> A switches', () => {
  it('keeps Case A search alive when resolving on B and restores results and query on return', async () => {
    const searchA = deferred<DiscoveryResults>()
    const seen: DiscoveryState[] = []
    const api: DiscoveryApiDeps = {
      searchCaseDiscovery: vi.fn((p: string) => (p === 'PT-A' ? searchA.promise : Promise.resolve(RESULTS_B))),
      listCaseAttachments: vi.fn(async () => []),
      attachDiscoveryResult: vi.fn(async () => ATT_A),
      removeCaseAttachment: vi.fn(async () => ATT_A),
    }
    const cache = createDiscoveryCache({ api })
    cache.subscribe(s => seen.push(s))

    cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    cache.setQueryInput(KEY_A, 'alpha')
    const pSearchA = cache.getController('PT-A', CASE_A).search('alpha')

    cache.activate({ patientRef: 'PT-B', caseId: CASE_B, revision: 1 })
    expect(cache.getActiveKey()).toBe(KEY_B)
    expect(cache.getQueryInput(KEY_B)).toBe('')

    searchA.resolve(RESULTS_A)
    await pSearchA

    expect(seen.some(s => s.caseKey === KEY_A && s.results?.query === 'alpha')).toBe(false)
    expect(cache.peekState(KEY_B).results).toBeNull()

    const restoredA = cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    expect(restoredA.caseKey).toBe(KEY_A)
    expect(restoredA.results).toEqual(RESULTS_A)
    expect(cache.getQueryInput(KEY_A)).toBe('alpha')
  })
})

describe('FE-01 pending search & loadAttachments kept alive across B -> A switch-back', () => {
  it('restores in-flight flags without duplicate GET and delivers results once resolved back on A', async () => {
    const loadA = deferred<CaseAttachment[]>()
    const searchA = deferred<DiscoveryResults>()
    const listMock = vi.fn((p: string) => (p === 'PT-A' ? loadA.promise : Promise.resolve([ATT_B])))
    const cache = createDiscoveryCache({
      api: {
        searchCaseDiscovery: vi.fn(() => searchA.promise),
        listCaseAttachments: listMock,
        attachDiscoveryResult: vi.fn(async () => ATT_A),
        removeCaseAttachment: vi.fn(async () => ATT_A),
      },
    })
    const activeSnapshots: DiscoveryState[] = []
    cache.subscribe(s => activeSnapshots.push(s))

    cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    const pSearchA = cache.getController('PT-A', CASE_A).search('alpha')
    cache.activate({ patientRef: 'PT-B', caseId: CASE_B, revision: 1 })

    const backWhilePending = cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    expect(backWhilePending.isSearching).toBe(true)
    expect(backWhilePending.isLoadingAttachments).toBe(true)
    expect(listMock.mock.calls.filter(c => c[0] === 'PT-A')).toHaveLength(1)

    loadA.resolve([ATT_A])
    searchA.resolve(RESULTS_A)
    await pSearchA

    const latest = activeSnapshots[activeSnapshots.length - 1]
    expect(latest.caseKey).toBe(KEY_A)
    expect(latest.results).toEqual(RESULTS_A)
    expect(latest.attachments).toEqual([ATT_A])
  })
})

describe('FE-01 attach and remove across Case A -> B -> A', () => {
  it('keeps pending attach and remove on A isolated from B and intact on return', async () => {
    const attachA = deferred<CaseAttachment>()
    const removeA = deferred<CaseAttachment>()
    const cache = createDiscoveryCache({
      api: {
        searchCaseDiscovery: vi.fn(async () => RESULTS_A),
        listCaseAttachments: vi.fn(async p => (p === 'PT-A' ? [] : [ATT_B])),
        attachDiscoveryResult: vi.fn(async () => attachA.promise),
        removeCaseAttachment: vi.fn(async () => removeA.promise),
      },
    })
    const seenOnB: DiscoveryState[] = []

    cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    const ctrlA = cache.getController('PT-A', CASE_A)
    await ctrlA.search('alpha')
    const pAttachA = ctrlA.attach(ITEM_A)

    cache.activate({ patientRef: 'PT-B', caseId: CASE_B, revision: 1 })
    cache.subscribe(s => { if (cache.getActiveKey() === KEY_B) seenOnB.push(s) })
    attachA.resolve(ATT_A)
    await pAttachA

    expect(seenOnB.every(s => s.caseKey === KEY_B)).toBe(true)
    expect(cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 }).attachments).toEqual([ATT_A])

    const pRemoveA = ctrlA.remove(ATT_A)
    cache.activate({ patientRef: 'PT-B', caseId: CASE_B, revision: 1 })
    removeA.resolve(ATT_A)
    await pRemoveA

    expect(cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 }).attachments).toEqual([])
  })
})

describe('FE-G01 synchronous Render-1 key selection and same-caseId isolation', () => {
  it('drops stale hook state immediately on target switch and isolates identical caseId across patients', async () => {
    const cache = createDiscoveryCache({
      api: {
        searchCaseDiscovery: vi.fn(async p => ({ ...RESULTS_A, query: p })),
        listCaseAttachments: vi.fn(async () => []),
        attachDiscoveryResult: vi.fn(async () => ATT_A),
        removeCaseAttachment: vi.fn(async () => ATT_A),
      },
    })
    cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    await cache.getController('PT-A', CASE_A).search('PT-A')

    const snapshotA = { cache, state: cache.peekState(KEY_A), query: 'alpha' }
    const onSwitchToB = selectVisibleDiscoverySnapshot(snapshotA, `PT-B:${CASE_A}`, cache, 1)
    expect(onSwitchToB.state.caseKey).toBe(`PT-B:${CASE_A}`)
    expect(onSwitchToB.state.results).toBeNull()
    expect(onSwitchToB.query).toBe('')

    const onReturnToA = selectVisibleDiscoverySnapshot(onSwitchToB, KEY_A, cache, 1)
    expect(onReturnToA.state.caseKey).toBe(KEY_A)
    expect(onReturnToA.state.results?.query).toBe('PT-A')
  })
})

it('selects discovery data from the replacement cache when the case stays selected', async () => {
  const previousCache = createDiscoveryCache({
    api: {
      searchCaseDiscovery: vi.fn(async () => RESULTS_A),
      listCaseAttachments: vi.fn(async () => [ATT_A]),
      attachDiscoveryResult: vi.fn(async () => ATT_A),
      removeCaseAttachment: vi.fn(async () => ATT_A),
    },
  })
  const replacementCache = createDiscoveryCache({
    api: {
      searchCaseDiscovery: vi.fn(async () => RESULTS_B),
      listCaseAttachments: vi.fn(async () => [ATT_B]),
      attachDiscoveryResult: vi.fn(async () => ATT_B),
      removeCaseAttachment: vi.fn(async () => ATT_B),
    },
  })
  const previousController = previousCache.getController('PT-A', CASE_A, 1)
  await previousController.loadAttachments()
  await previousController.search('alpha')
  previousCache.setQueryInput(KEY_A, 'alpha')
  const snapshot = { cache: previousCache, state: previousCache.peekState(KEY_A), query: 'alpha' }

  expect(selectVisibleDiscoverySnapshot(snapshot, KEY_A, previousCache, 1)).toMatchObject({
    state: { caseKey: KEY_A, results: RESULTS_A, attachments: [ATT_A] }, query: 'alpha',
  })
  expect(selectVisibleDiscoverySnapshot(snapshot, KEY_A, replacementCache, 1)).toMatchObject({
    state: { caseKey: KEY_A, results: null, attachments: [] }, query: '',
  })

  const replacementController = replacementCache.getController('PT-A', CASE_A, 1)
  await replacementController.loadAttachments()
  await replacementController.search('beta')
  replacementCache.setQueryInput(KEY_A, 'beta')
  expect(selectVisibleDiscoverySnapshot(snapshot, KEY_A, replacementCache, 1)).toMatchObject({
    state: { caseKey: KEY_A, results: RESULTS_B, attachments: [ATT_B] }, query: 'beta',
  })
})

describe('B1 review fix 1: reload attachments on case activation', () => {
  it('reloads attachments when reopening a case even after an earlier load succeeded', async () => {
    const attA2: CaseAttachment = { ...ATT_A, attachment_id: 'att-a-2' }
    let serverAttachments: CaseAttachment[] = [ATT_A]
    const listMock = vi.fn(async (p: string) => (p === 'PT-A' ? [...serverAttachments] : [ATT_B]))
    const cache = createDiscoveryCache({
      api: {
        searchCaseDiscovery: vi.fn(async () => RESULTS_A),
        listCaseAttachments: listMock,
        attachDiscoveryResult: vi.fn(async () => ATT_A),
        removeCaseAttachment: vi.fn(async () => ATT_A),
      },
    })

    cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 1 })
    await Promise.resolve()
    await cache.getController('PT-A', CASE_A).search('alpha')
    cache.setQueryInput(KEY_A, 'alpha')
    expect(cache.peekState(KEY_A).attachments).toEqual([ATT_A])

    cache.activate({ patientRef: 'PT-B', caseId: CASE_B, revision: 1 })
    await Promise.resolve()
    serverAttachments = [ATT_A, attA2]

    const reopened = cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 2 })
    expect(reopened.results).toEqual(RESULTS_A)
    expect(reopened.staleQuery).toBe(true)
    expect(cache.getQueryInput(KEY_A)).toBe('alpha')
    await vi.waitFor(() => {
      expect(listMock.mock.calls.filter(c => c[0] === 'PT-A')).toHaveLength(2)
      expect(cache.peekState(KEY_A).attachments).toEqual([ATT_A, attA2])
    })

    cache.activate({ patientRef: 'PT-B', caseId: CASE_B, revision: 1 })
    serverAttachments = [attA2]
    cache.activate({ patientRef: 'PT-A', caseId: CASE_A, revision: 2 })
    await vi.waitFor(() => {
      expect(listMock.mock.calls.filter(c => c[0] === 'PT-A')).toHaveLength(3)
      expect(cache.peekState(KEY_A).attachments).toEqual([attA2])
    })
  })
})
