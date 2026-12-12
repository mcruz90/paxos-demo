import { describe, expect, it, vi } from 'vitest'
import { ApiError, type RequestOpts } from '../../lib/api'
import type { CaseAssessment, CaseListItem, CaseListResponse } from '../../lib/wire'
import {
  createLiveCaseQueueController,
  type LiveCaseQueueApiDeps,
} from './liveCaseQueueController'

const SHA = 'a'.repeat(64)

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const flush = () => new Promise<void>(r => setTimeout(r, 0))

function makeItem(n: number): CaseListItem {
  return {
    case_id: `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`,
    patient_ref: `PT-${n}`,
    revision: 1,
    data_origin: 'synthetic',
    created_at: `2026-12-01T10:0${n}:00Z`,
  }
}

function makeAssessment(id: string): CaseAssessment {
  return {
    revision: 1,
    ready: true,
    pathway: 'swallowing',
    blockers: [],
    policy_sha256: SHA,
    age_years: 7,
    next_action: `next-${id}`,
    findings: [],
  }
}

describe('liveCaseQueueController (M1 & L2)', () => {
  it('fetches each key once across N items and completion never aborts other in-flight requests', async () => {
    const pageItems = [1, 2, 3, 4, 5].map(makeItem)
    const requests = new Map<string, { deferred: ReturnType<typeof deferred<CaseAssessment>>; signal?: AbortSignal }>()
    const getCaseAssessment = vi.fn((patientRef: string, caseId: string, opts?: RequestOpts) => {
      const d = deferred<CaseAssessment>()
      requests.set(`${patientRef}:${caseId}`, { deferred: d, signal: opts?.signal })
      return d.promise
    })
    const api: LiveCaseQueueApiDeps = {
      listCases: vi.fn(async () => ({ cases: pageItems, next_cursor: null })),
      getCaseAssessment,
    }
    const ctrl = createLiveCaseQueueController({ api })

    await ctrl.loadFirstPage()
    expect(getCaseAssessment).toHaveBeenCalledTimes(5)

    // Complete item 1: siblings 2..5 stay non-aborted and total calls remain 5.
    const first = pageItems[0]
    requests.get(`${first.patient_ref}:${first.case_id}`)!.deferred.resolve(makeAssessment(first.case_id))
    await flush()

    expect(ctrl.getState().assessmentsByCaseId[first.case_id]?.next_action).toBe(`next-${first.case_id}`)
    for (const item of pageItems.slice(1)) {
      const req = requests.get(`${item.patient_ref}:${item.case_id}`)!
      expect(req.signal?.aborted).toBe(false)
    }
    expect(getCaseAssessment).toHaveBeenCalledTimes(5)

    for (const item of pageItems.slice(1)) {
      requests.get(`${item.patient_ref}:${item.case_id}`)!.deferred.resolve(makeAssessment(item.case_id))
    }
    await flush()
    expect(getCaseAssessment).toHaveBeenCalledTimes(5)
    expect(Object.keys(ctrl.getState().assessmentsByCaseId)).toHaveLength(5)
  })

  it('loadMore keeps completed/in-flight assessments untouched and fetches only new items', async () => {
    const p1 = [makeItem(1), makeItem(2)]
    const p2 = [makeItem(3), makeItem(4)]
    const requests = new Map<string, { deferred: ReturnType<typeof deferred<CaseAssessment>>; signal?: AbortSignal }>()
    const getCaseAssessment = vi.fn((patientRef: string, caseId: string, opts?: RequestOpts) => {
      const d = deferred<CaseAssessment>()
      requests.set(`${patientRef}:${caseId}`, { deferred: d, signal: opts?.signal })
      return d.promise
    })
    const listCases = vi
      .fn<LiveCaseQueueApiDeps['listCases']>()
      .mockResolvedValueOnce({ cases: p1, next_cursor: 'cur-1' })
      .mockResolvedValueOnce({ cases: p2, next_cursor: null })

    const ctrl = createLiveCaseQueueController({ api: { listCases, getCaseAssessment } })
    await ctrl.loadFirstPage()
    requests.get(`${p1[0].patient_ref}:${p1[0].case_id}`)!.deferred.resolve(makeAssessment(p1[0].case_id))
    await flush()

    await ctrl.loadMore()
    expect(requests.get(`${p1[1].patient_ref}:${p1[1].case_id}`)!.signal?.aborted).toBe(false)
    expect(getCaseAssessment).toHaveBeenCalledTimes(4)
  })

  it('aborts in-flight assessments when refresh replaces the list and on dispose', async () => {
    const p1 = [makeItem(1), makeItem(2)]
    const p2 = [makeItem(3)]
    const signals: AbortSignal[] = []
    const getCaseAssessment = vi.fn((_p: string, _caseId: string, opts?: RequestOpts) => {
      if (opts?.signal) signals.push(opts.signal)
      return deferred<CaseAssessment>().promise
    })
    const listCases = vi
      .fn<LiveCaseQueueApiDeps['listCases']>()
      .mockResolvedValueOnce({ cases: p1, next_cursor: null })
      .mockResolvedValueOnce({ cases: p2, next_cursor: null })

    const onChange = vi.fn()
    const ctrl = createLiveCaseQueueController({ api: { listCases, getCaseAssessment }, onChange })
    await ctrl.loadFirstPage()
    expect(signals).toHaveLength(2)
    expect(signals.every(s => !s.aborted)).toBe(true)

    await ctrl.refresh()
    expect(signals[0].aborted).toBe(true)
    expect(signals[1].aborted).toBe(true)
    expect(signals).toHaveLength(3)
    expect(signals[2].aborted).toBe(false)

    const changesBeforeDispose = onChange.mock.calls.length
    ctrl.dispose()
    expect(signals[2].aborted).toBe(true)
    expect(onChange).toHaveBeenCalledTimes(changesBeforeDispose)
  })

  it('aborts loadMore via AbortSignal on dispose and ignores late response (L2)', async () => {
    const p1 = [makeItem(1)]
    const loadMoreDeferred = deferred<CaseListResponse>()
    let loadMoreSignal: AbortSignal | undefined
    const listCases = vi.fn<LiveCaseQueueApiDeps['listCases']>((params, opts) => {
      if (params?.cursor) {
        loadMoreSignal = opts?.signal
        return loadMoreDeferred.promise
      }
      return Promise.resolve({ cases: p1, next_cursor: 'cur-1' })
    })
    const onChange = vi.fn()
    const ctrl = createLiveCaseQueueController({
      api: { listCases, getCaseAssessment: vi.fn(async () => makeAssessment('1')) },
      onChange,
    })
    await ctrl.loadFirstPage()

    const pendingMore = ctrl.loadMore()
    expect(loadMoreSignal).toBeDefined()
    expect(loadMoreSignal?.aborted).toBe(false)

    const countBeforeDispose = onChange.mock.calls.length
    ctrl.dispose()
    expect(loadMoreSignal?.aborted).toBe(true)

    loadMoreDeferred.resolve({ cases: [makeItem(2)], next_cursor: null })
    await pendingMore
    await flush()
    expect(onChange).toHaveBeenCalledTimes(countBeforeDispose)
    expect(ctrl.getState().items).toHaveLength(1)
  })

  it('invokes onAuthExpire on 401 when not disposed', async () => {
    const onAuthExpire = vi.fn()
    const ctrl = createLiveCaseQueueController({
      api: {
        listCases: vi.fn(async () => ({ cases: [makeItem(1)], next_cursor: 'c1' })),
        getCaseAssessment: vi.fn(async () => {
          throw new ApiError(401, 'Session required')
        }),
      },
      onAuthExpire,
    })
    await ctrl.loadFirstPage()
    await flush()
    expect(onAuthExpire).toHaveBeenCalledTimes(1)
  })

  it('blocks loadMore via loading guard while a cursor is set and refresh is in flight (L3)', async () => {
    const refreshDeferred = deferred<CaseListResponse>()
    const listCases = vi
      .fn<LiveCaseQueueApiDeps['listCases']>()
      .mockResolvedValueOnce({ cases: [makeItem(1)], next_cursor: 'cur-old' })
      .mockImplementationOnce(() => refreshDeferred.promise)

    const ctrl = createLiveCaseQueueController({
      api: { listCases, getCaseAssessment: vi.fn(async () => makeAssessment('1')) },
    })
    await ctrl.loadFirstPage()
    expect(ctrl.getState().nextCursor).toBe('cur-old')

    const pendingRefresh = ctrl.refresh()
    expect(ctrl.getState().loading).toBe(true)
    expect(ctrl.getState().loadingMore).toBe(false)
    expect(ctrl.getState().nextCursor).toBe('cur-old')

    await ctrl.loadMore()
    expect(listCases).toHaveBeenCalledTimes(2)
    expect(ctrl.getState().loadingMore).toBe(false)

    refreshDeferred.resolve({ cases: [makeItem(2)], next_cursor: 'cur-new' })
    await pendingRefresh
    expect(ctrl.getState().loading).toBe(false)
    expect(ctrl.getState().items.map(i => i.case_id)).toEqual([makeItem(2).case_id])
    expect(ctrl.getState().nextCursor).toBe('cur-new')
  })

  it('late settlement of an aborted assessment does not delete the newer in-flight controller for the same key (L4)', async () => {
    const item1 = makeItem(1)
    const item2 = makeItem(2)
    const d1 = deferred<CaseAssessment>()
    const d2 = deferred<CaseAssessment>()
    const dItem2 = deferred<CaseAssessment>()
    const signals: AbortSignal[] = []
    let callsForItem1 = 0

    const getCaseAssessment = vi.fn((_p: string, caseId: string, opts?: RequestOpts) => {
      if (opts?.signal) signals.push(opts.signal)
      if (caseId === item1.case_id) {
        callsForItem1 += 1
        return callsForItem1 === 1 ? d1.promise : d2.promise
      }
      return dItem2.promise
    })

    const listCases = vi
      .fn<LiveCaseQueueApiDeps['listCases']>()
      .mockResolvedValueOnce({ cases: [item1], next_cursor: 'cur-1' })
      .mockResolvedValueOnce({ cases: [item1], next_cursor: 'cur-2' })
      .mockResolvedValueOnce({ cases: [item2], next_cursor: null })

    const ctrl = createLiveCaseQueueController({ api: { listCases, getCaseAssessment } })
    await ctrl.loadFirstPage()
    await ctrl.refresh()
    expect(signals[0].aborted).toBe(true)
    expect(signals[1].aborted).toBe(false)

    // Aborted request #1 settles late after refresh already started request #2 for the same key.
    d1.reject(new DOMException('Aborted', 'AbortError'))
    await flush()

    // Sibling page append must NOT duplicate request #2 for item1, and dispose must still abort signal #2.
    await ctrl.loadMore()
    expect(getCaseAssessment).toHaveBeenCalledTimes(3)
    ctrl.dispose()
    expect(signals[1].aborted).toBe(true)
  })

  it.each(['before', 'after'] as const)('aborts in-flight loadMore on refresh when old page resolves %s refresh (L5)', async order => {
    const [moreDef, refreshDef] = [deferred<CaseListResponse>(), deferred<CaseListResponse>()]
    let moreSignal: AbortSignal | undefined
    let firstCalls = 0
    const listCases = vi.fn<LiveCaseQueueApiDeps['listCases']>((params, opts) => {
      if (params?.cursor) { moreSignal = opts?.signal; return moreDef.promise }
      firstCalls += 1
      return firstCalls === 1 ? Promise.resolve({ cases: [makeItem(1)], next_cursor: 'cur-old' }) : refreshDef.promise
    })
    const ctrl = createLiveCaseQueueController({ api: { listCases, getCaseAssessment: vi.fn(async (_p, id) => makeAssessment(id)) } })
    await ctrl.loadFirstPage()
    const [pMore, pRef] = [ctrl.loadMore(), ctrl.refresh()]
    const finishMore = () => { moreDef.resolve({ cases: [makeItem(9)], next_cursor: 'cur-stale' }); return pMore }
    const finishRef = () => { refreshDef.resolve({ cases: [makeItem(2)], next_cursor: 'cur-new' }); return pRef }
    if (order === 'before') { await finishMore(); await finishRef() } else { await finishRef(); await finishMore() }
    expect(moreSignal?.aborted).toBe(true)
    expect(ctrl.getState().items.map(i => i.case_id)).toEqual([makeItem(2).case_id])
    expect(ctrl.getState().nextCursor).toBe('cur-new')
  })

  it('keeps existing assessments when refresh fails with a non-auth error (L6)', async () => {
    const item1 = makeItem(1)
    const listCases = vi.fn<LiveCaseQueueApiDeps['listCases']>().mockResolvedValueOnce({ cases: [item1], next_cursor: 'cur-old' }).mockRejectedValueOnce(new Error('boom'))
    const ctrl = createLiveCaseQueueController({ api: { listCases, getCaseAssessment: vi.fn(async (_p, id) => makeAssessment(id)) } })
    await ctrl.loadFirstPage()
    await flush()
    expect(ctrl.getState().assessmentsByCaseId[item1.case_id]?.next_action).toBe(`next-${item1.case_id}`)
    await ctrl.refresh()
    expect(ctrl.getState()).toMatchObject({ error: 'boom', loading: false, nextCursor: 'cur-old' })
    expect(ctrl.getState().items).toHaveLength(1)
    expect(ctrl.getState().assessmentsByCaseId[item1.case_id]?.next_action).toBe(`next-${item1.case_id}`)
  })
})
