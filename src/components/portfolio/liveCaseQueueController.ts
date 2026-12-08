import { ApiError, type RequestOpts } from '../../lib/api'
import type { CaseAssessment, CaseListItem, CaseListResponse } from '../../lib/wire'
import { assessmentCacheKey, mergeCasePages } from './liveCaseQueue'

const DEFAULT_PAGE_SIZE = 20

export interface LiveCaseQueueApiDeps {
  listCases: (params?: { limit?: number; cursor?: string }, opts?: RequestOpts) => Promise<CaseListResponse>
  getCaseAssessment: (patientRef: string, caseId: string, opts?: RequestOpts) => Promise<CaseAssessment>
}

export interface LiveCaseQueueControllerState {
  items: CaseListItem[]
  nextCursor: string | null
  assessmentsByCaseId: Record<string, CaseAssessment>
  assessmentErrorsByCaseId: Record<string, string>
  loading: boolean
  loadingMore: boolean
  error: string | null
}

export interface LiveCaseQueueController {
  getState: () => LiveCaseQueueControllerState
  loadFirstPage: () => Promise<void>
  loadMore: () => Promise<void>
  refresh: () => Promise<void>
  dispose: () => void
}

function isAuthError(err: unknown): boolean {
  return err instanceof ApiError && err.status === 401
}

function projectByCaseId<T>(items: CaseListItem[], byKey: Record<string, T>): Record<string, T> {
  const out: Record<string, T> = {}
  for (const item of items) {
    const hit = byKey[assessmentCacheKey(item)]
    if (hit !== undefined) out[item.case_id] = hit
  }
  return out
}

export function createLiveCaseQueueController({
  api,
  pageSize = DEFAULT_PAGE_SIZE,
  onAuthExpire,
  onChange,
}: {
  api: LiveCaseQueueApiDeps
  pageSize?: number
  onAuthExpire?: () => void
  onChange?: (state: LiveCaseQueueControllerState) => void
}): LiveCaseQueueController {
  let disposed = false
  let listController: AbortController | null = null
  let loadMoreController: AbortController | null = null
  const inFlightAssessments = new Map<string, AbortController>()

  let items: CaseListItem[] = []
  let nextCursor: string | null = null
  let loading = true
  let loadingMore = false
  let error: string | null = null
  let assessmentsByKey: Record<string, CaseAssessment> = {}
  let errorsByKey: Record<string, string> = {}

  let snapshot: LiveCaseQueueControllerState = {
    items: [],
    nextCursor: null,
    assessmentsByCaseId: {},
    assessmentErrorsByCaseId: {},
    loading: true,
    loadingMore: false,
    error: null,
  }

  const emit = () => {
    if (disposed) return
    snapshot = {
      items,
      nextCursor,
      assessmentsByCaseId: projectByCaseId(items, assessmentsByKey),
      assessmentErrorsByCaseId: projectByCaseId(items, errorsByKey),
      loading,
      loadingMore,
      error,
    }
    onChange?.(snapshot)
  }

  const abortAllAssessments = () => {
    for (const ctrl of inFlightAssessments.values()) ctrl.abort()
    inFlightAssessments.clear()
  }

  const syncAssessments = (nextItems: CaseListItem[]) => {
    if (disposed) return
    const activeKeys = new Set(nextItems.map(assessmentCacheKey))
    for (const [key, ctrl] of inFlightAssessments.entries()) {
      if (!activeKeys.has(key)) {
        ctrl.abort()
        inFlightAssessments.delete(key)
      }
    }
    for (const item of nextItems) {
      const key = assessmentCacheKey(item)
      if (assessmentsByKey[key] || errorsByKey[key] || inFlightAssessments.has(key)) continue
      const ctrl = new AbortController()
      inFlightAssessments.set(key, ctrl)
      void api.getCaseAssessment(item.patient_ref, item.case_id, { signal: ctrl.signal })
        .then(data => {
          if (inFlightAssessments.get(key) === ctrl) inFlightAssessments.delete(key)
          if (disposed || ctrl.signal.aborted) return
          assessmentsByKey = { ...assessmentsByKey, [key]: data }
          emit()
        })
        .catch(err => {
          if (inFlightAssessments.get(key) === ctrl) inFlightAssessments.delete(key)
          if (disposed || ctrl.signal.aborted) return
          if (isAuthError(err)) {
            onAuthExpire?.()
            return
          }
          const msg = err instanceof Error ? err.message : 'Unable to load assessment'
          errorsByKey = { ...errorsByKey, [key]: msg }
          emit()
        })
    }
  }

  const loadFirstPage = async (clearAssessments = false) => {
    if (disposed) return
    listController?.abort()
    loadMoreController?.abort()
    loadMoreController = null
    const ctrl = new AbortController()
    listController = ctrl
    loading = true
    loadingMore = false
    error = null
    emit()
    try {
      const page = await api.listCases({ limit: pageSize }, { signal: ctrl.signal })
      if (disposed || ctrl.signal.aborted) return
      if (clearAssessments) {
        abortAllAssessments()
        assessmentsByKey = {}
        errorsByKey = {}
      }
      items = page.cases
      nextCursor = page.next_cursor ?? null
      loading = false
      emit()
      syncAssessments(items)
    } catch (err) {
      if (disposed || ctrl.signal.aborted) return
      loading = false
      if (isAuthError(err)) {
        emit()
        onAuthExpire?.()
        return
      }
      error = err instanceof Error ? err.message : 'Unable to load cases'
      emit()
    } finally {
      if (listController === ctrl) listController = null
    }
  }

  const loadMore = async () => {
    if (disposed || loading || !nextCursor || loadingMore) return
    loadMoreController?.abort()
    const ctrl = new AbortController()
    loadMoreController = ctrl
    loadingMore = true
    error = null
    emit()
    try {
      const page = await api.listCases({ limit: pageSize, cursor: nextCursor }, { signal: ctrl.signal })
      if (disposed || ctrl.signal.aborted) return
      items = mergeCasePages(items, page.cases)
      nextCursor = page.next_cursor ?? null
      loadingMore = false
      emit()
      syncAssessments(items)
    } catch (err) {
      if (disposed || ctrl.signal.aborted) return
      loadingMore = false
      if (isAuthError(err)) {
        emit()
        onAuthExpire?.()
        return
      }
      error = err instanceof Error ? err.message : 'Unable to load more cases'
      emit()
    } finally {
      if (loadMoreController === ctrl) loadMoreController = null
    }
  }

  const refresh = async () => {
    if (disposed) return
    await loadFirstPage(true)
  }

  const dispose = () => {
    disposed = true
    listController?.abort()
    listController = null
    loadMoreController?.abort()
    loadMoreController = null
    abortAllAssessments()
  }

  return { getState: () => snapshot, loadFirstPage: () => loadFirstPage(false), loadMore, refresh, dispose }
}
