import { describe, expect, it, vi } from 'vitest'
import type { CaseAttachment, DiscoveryResults, FullTextResult } from '../../lib/wire'
import type { DiscoveryApiDeps } from './caseDiscovery'
import { createDiscoveryCache } from './caseDiscoveryCache'

const SHA = 'a'.repeat(64)

function caseId(idx: number): string {
  return `11111111-2222-4333-8444-${String(idx).padStart(12, '0')}`
}

function caseKey(idx: number): string {
  return `PT-${idx}:${caseId(idx)}`
}

function makeResults(idx: number): DiscoveryResults {
  const item: FullTextResult = {
    availability: 'full_text', category: 'clinical_note', content_sha256: SHA,
    start: 0, end: 10, excerpt: `Patient-${idx} clinical excerpt`,
    result_id: `22222222-3333-4444-8555-${String(idx).padStart(12, '0')}`,
    source_id: `src-${idx}`, source_version_id: `v-${idx}`, title: `Note ${idx}`,
  }
  return { query_id: `q-${idx}`, query: `query-${idx}`, revision: 1, items: [item] }
}

function makeAttachment(idx: number): CaseAttachment {
  return {
    attachment_id: `att-${idx}`, actor_id: 'dr.test', attached_at: '2026-12-01T00:00:00Z',
    item: makeResults(idx).items[0], role: 'patient_evidence',
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(res => { resolve = res })
  return { promise, resolve }
}

function makeApi(overrides: Partial<DiscoveryApiDeps> = {}): DiscoveryApiDeps {
  return {
    searchCaseDiscovery: vi.fn(async p => makeResults(Number(p.slice(3)))),
    listCaseAttachments: vi.fn(async () => []),
    attachDiscoveryResult: vi.fn(async p => makeAttachment(Number(p.slice(3)))),
    removeCaseAttachment: vi.fn(async p => makeAttachment(Number(p.slice(3)))),
    ...overrides,
  }
}

describe('B1 review fix 2: LRU cap on controllers and queries', () => {
  it('evicts oldest idle controllers and query inputs past 25 cases while keeping touched cases', async () => {
    const cache = createDiscoveryCache({ api: makeApi() })
    for (let i = 0; i < 25; i++) {
      cache.activate({ patientRef: `PT-${i}`, caseId: caseId(i), revision: 1 })
      await cache.getController(`PT-${i}`, caseId(i)).search(`query-${i}`)
      cache.setQueryInput(caseKey(i), `query-${i}`)
    }
    expect(cache.size()).toBe(25)

    // Reopen case 0 so it becomes MRU; case 1 is now the LRU candidate.
    cache.activate({ patientRef: 'PT-0', caseId: caseId(0), revision: 1 })
    await Promise.resolve()

    cache.activate({ patientRef: 'PT-25', caseId: caseId(25), revision: 1 })
    await cache.getController('PT-25', caseId(25)).search('query-25')
    cache.setQueryInput(caseKey(25), 'query-25')

    expect(cache.size()).toBe(25)
    expect(cache.peekState(caseKey(1)).results).toBeNull()
    expect(cache.getQueryInput(caseKey(1))).toBe('')
    expect(cache.peekState(caseKey(0)).results?.query).toBe('query-0')
    expect(cache.getQueryInput(caseKey(0))).toBe('query-0')
  })

  it('never evicts the active case even when 26 other controllers are populated', async () => {
    const cache = createDiscoveryCache({ api: makeApi() })
    cache.activate({ patientRef: 'PT-0', caseId: caseId(0), revision: 1 })
    await cache.getController('PT-0', caseId(0)).search('query-0')
    cache.setQueryInput(caseKey(0), 'keep-active-query')

    for (let i = 1; i <= 26; i++) {
      await cache.getController(`PT-${i}`, caseId(i), 1).search(`query-${i}`)
      cache.setQueryInput(caseKey(i), `query-${i}`)
    }

    expect(cache.size()).toBe(25)
    expect(cache.getActiveKey()).toBe(caseKey(0))
    expect(cache.peekState(caseKey(0)).results?.query).toBe('query-0')
    expect(cache.getQueryInput(caseKey(0))).toBe('keep-active-query')
    expect(cache.peekState(caseKey(1)).results).toBeNull()
    expect(cache.getQueryInput(caseKey(1))).toBe('')
  })
})

describe('B1 review fix 2: in-flight protection during LRU eviction', () => {
  it('never evicts a case with an in-flight search and delivers results when returning', async () => {
    const pendingSearch = deferred<DiscoveryResults>()
    const cache = createDiscoveryCache({
      api: makeApi({
        searchCaseDiscovery: vi.fn(p => (p === 'PT-0' ? pendingSearch.promise : Promise.resolve(makeResults(Number(p.slice(3)))))),
      }),
    })

    cache.activate({ patientRef: 'PT-0', caseId: caseId(0), revision: 1 })
    await Promise.resolve()
    const p0 = cache.getController('PT-0', caseId(0)).search('alpha')
    cache.setQueryInput(caseKey(0), 'alpha')

    for (let i = 1; i <= 26; i++) {
      cache.activate({ patientRef: `PT-${i}`, caseId: caseId(i), revision: 1 })
      await Promise.resolve()
    }

    expect(cache.size()).toBe(25)
    expect(cache.peekState(caseKey(0)).isSearching).toBe(true)
    expect(cache.getQueryInput(caseKey(0))).toBe('alpha')
    expect(cache.peekState(caseKey(1)).results).toBeNull()

    pendingSearch.resolve(makeResults(0))
    await p0
    const restored = cache.activate({ patientRef: 'PT-0', caseId: caseId(0), revision: 1 })
    expect(restored.results?.query).toBe('query-0')
  })
})

describe('B1 review fix 2: overflow trim and attach in-flight protection', () => {
  it('keeps >25 cases when all are in-flight and trims back to 25 once requests settle', async () => {
    const pending = Array.from({ length: 27 }, () => deferred<DiscoveryResults>())
    const cache = createDiscoveryCache({
      api: makeApi({ searchCaseDiscovery: vi.fn(p => pending[Number(p.slice(3))].promise) }),
    })
    const tasks: Promise<void>[] = []
    for (let i = 0; i < 27; i++) {
      cache.activate({ patientRef: `PT-${i}`, caseId: caseId(i), revision: 1 })
      tasks.push(cache.getController(`PT-${i}`, caseId(i)).search(`q-${i}`))
    }
    expect(cache.size()).toBe(27)

    pending[0].resolve(makeResults(0))
    pending[1].resolve(makeResults(1))
    await Promise.all([tasks[0], tasks[1]])
    expect(cache.size()).toBe(25)
    expect(cache.peekState(caseKey(0)).results).toBeNull()
    expect(cache.peekState(caseKey(1)).results).toBeNull()
  })

  it('never evicts a case with an in-flight attach action', async () => {
    const pendingAttach = deferred<CaseAttachment>()
    const cache = createDiscoveryCache({
      api: makeApi({ attachDiscoveryResult: vi.fn(() => pendingAttach.promise) }),
    })
    cache.activate({ patientRef: 'PT-0', caseId: caseId(0), revision: 1 })
    await cache.getController('PT-0', caseId(0)).search('query-0')
    const pAttach = cache.getController('PT-0', caseId(0)).attach(makeResults(0).items[0])

    for (let i = 1; i <= 26; i++) {
      cache.activate({ patientRef: `PT-${i}`, caseId: caseId(i), revision: 1 })
      await Promise.resolve()
    }
    expect(cache.size()).toBe(25)
    expect(cache.peekState(caseKey(0)).busyActionKey).toMatch(/^attach:/)

    pendingAttach.resolve(makeAttachment(0))
    await pAttach
    expect(cache.activate({ patientRef: 'PT-0', caseId: caseId(0), revision: 1 }).attachments).toEqual([makeAttachment(0)])
  })
})
