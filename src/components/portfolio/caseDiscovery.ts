import type { RequestOpts } from '../../lib/api'
import type { CaseAttachment, DiscoveryItem } from '../../lib/wire'
import {
  createInitialDiscoveryState,
  defaultUuid,
  discoveryCaseKey,
  formatAttachmentSpan,
  inspectDiscoveryItem,
  isAuthError,
  isRetryableSearchError,
  mapDiscoveryError,
  type DiscoveryApiDeps,
  type DiscoveryState,
  type InspectedDiscoverySpan,
} from './caseDiscoveryHelpers'

export {
  createInitialDiscoveryState,
  defaultUuid,
  discoveryCaseKey,
  formatAttachmentSpan,
  inspectDiscoveryItem,
  mapDiscoveryError,
  type DiscoveryApiDeps,
  type DiscoveryState,
  type InspectedDiscoverySpan,
}

export interface DiscoveryController {
  caseKey: string
  getState: () => DiscoveryState
  hasInFlight: () => boolean
  setRevision: (rev: number | null) => void
  inspect: (item: DiscoveryItem | null) => void
  loadAttachments: () => Promise<void>
  search: (query: string) => Promise<void>
  attach: (item: DiscoveryItem) => Promise<void>
  remove: (attachment: CaseAttachment) => Promise<void>
}

export interface DiscoveryControllerDeps {
  patientRef: string
  caseId: string
  initialRevision: number | null
  api: DiscoveryApiDeps
  getOpts?: () => RequestOpts | undefined
  makeRequestId?: () => string
  onAuthExpire?: () => void
  onChange?: (state: DiscoveryState) => void
  onSettled?: () => void
}

interface PendingLoadDelta {
  added: CaseAttachment[]
  removedIds: Set<string>
}

interface ControllerRuntime {
  patientRef: string
  caseId: string
  api: DiscoveryApiDeps
  getOpts?: () => RequestOpts | undefined
  onAuthExpire?: () => void
  onSettled?: () => void
  getState: () => DiscoveryState
  update: (patch: Partial<DiscoveryState>) => void
  getOrCreateRequestId: (key: string) => string
  clearRequestId: (key: string) => void
  getSearchRequestId: (query: string, expectedRevision: number) => string
  clearPendingSearch: () => void
  inFlight: Map<string, Promise<void>>
  activeLoadDelta: PendingLoadDelta | null
  setActiveLoadDelta: (delta: PendingLoadDelta | null) => void
}

function settleIfIdle(rt: ControllerRuntime): void {
  if (rt.inFlight.size === 0 && !rt.getState().isSearching) rt.onSettled?.()
}

async function resolveRevision(rt: ControllerRuntime): Promise<number | null> {
  const current = rt.getState().revision
  if (current !== null) return current
  if (!rt.api.getCaseRecord) return null
  const record = await rt.api.getCaseRecord(rt.patientRef, rt.caseId, rt.getOpts?.())
  const latest = rt.getState().revision
  const nextRevision = latest === null ? record.revision : Math.max(latest, record.revision)
  rt.update({ revision: nextRevision })
  return nextRevision
}

async function executeSearch(rt: ControllerRuntime, query: string): Promise<void> {
  if (rt.getState().isSearching) return
  rt.update({ isSearching: true, discoveryError: null, actionError: null })
  try {
    const expectedRevision = await resolveRevision(rt)
    if (expectedRevision === null) {
      rt.clearPendingSearch()
      rt.update({ isSearching: false, discoveryError: 'not available' })
      return
    }
    const res = await rt.api.searchCaseDiscovery(
      rt.patientRef, rt.caseId,
      { expected_revision: expectedRevision, query, request_id: rt.getSearchRequestId(query, expectedRevision) },
      rt.getOpts?.(),
    )
    const latest = rt.getState().revision
    const nextRevision = latest === null ? res.revision : Math.max(latest, res.revision)
    rt.clearPendingSearch()
    rt.update({ results: res, revision: nextRevision, isSearching: false, staleQuery: nextRevision !== res.revision, inspectedItem: null })
  } catch (err) {
    if (!isRetryableSearchError(err)) rt.clearPendingSearch()
    if (isAuthError(err)) { rt.update({ isSearching: false }); rt.onAuthExpire?.(); return }
    rt.update({ isSearching: false, discoveryError: mapDiscoveryError(err) })
  } finally {
    settleIfIdle(rt)
  }
}

function mergeAttachmentList(list: CaseAttachment[], created: CaseAttachment): CaseAttachment[] {
  return list.some(a => a.attachment_id === created.attachment_id) ? list : [...list, created]
}

function executeAttach(rt: ControllerRuntime, item: DiscoveryItem): Promise<void> {
  const actionKey = `attach:${item.result_id}`
  const existing = rt.inFlight.get(actionKey)
  if (existing) return existing
  const task = (async () => {
    rt.update({ busyActionKey: actionKey, actionError: null })
    try {
      const state = rt.getState()
      const expectedRevision = state.results?.revision ?? state.revision
      if (expectedRevision === null) { rt.update({ busyActionKey: null, actionError: 'run the search again' }); return }
      const created = await rt.api.attachDiscoveryResult(
        rt.patientRef, rt.caseId,
        { expected_revision: expectedRevision, request_id: rt.getOrCreateRequestId(actionKey), result_id: item.result_id },
        rt.getOpts?.(),
      )
      rt.clearRequestId(actionKey)
      if (rt.activeLoadDelta) {
        rt.activeLoadDelta.removedIds.delete(created.attachment_id)
        rt.activeLoadDelta.added = mergeAttachmentList(rt.activeLoadDelta.added, created)
      }
      rt.update({ attachments: mergeAttachmentList(rt.getState().attachments, created), busyActionKey: null, attachmentsError: null })
    } catch (err) {
      if (isAuthError(err)) { rt.update({ busyActionKey: null }); rt.onAuthExpire?.(); return }
      rt.update({ busyActionKey: null, actionError: mapDiscoveryError(err) })
    } finally {
      rt.inFlight.delete(actionKey)
      settleIfIdle(rt)
    }
  })()
  rt.inFlight.set(actionKey, task)
  return task
}

function executeRemove(rt: ControllerRuntime, attachment: CaseAttachment): Promise<void> {
  const actionKey = `remove:${attachment.attachment_id}`
  const existing = rt.inFlight.get(actionKey)
  if (existing) return existing
  const task = (async () => {
    rt.update({ busyActionKey: actionKey, actionError: null })
    try {
      const expectedRevision = await resolveRevision(rt)
      if (expectedRevision === null) { rt.update({ busyActionKey: null, actionError: 'not available' }); return }
      await rt.api.removeCaseAttachment(
        rt.patientRef, rt.caseId, attachment.attachment_id,
        { expected_revision: expectedRevision, request_id: rt.getOrCreateRequestId(actionKey) },
        rt.getOpts?.(),
      )
      rt.clearRequestId(actionKey)
      if (rt.activeLoadDelta) {
        rt.activeLoadDelta.removedIds.add(attachment.attachment_id)
        rt.activeLoadDelta.added = rt.activeLoadDelta.added.filter(a => a.attachment_id !== attachment.attachment_id)
      }
      const cur = rt.getState()
      const next = cur.attachments.filter(a => a.attachment_id !== attachment.attachment_id)
      const nextInspected = cur.inspectedItem?.result_id === attachment.item.result_id ? null : cur.inspectedItem
      rt.update({ attachments: next, busyActionKey: null, inspectedItem: nextInspected })
    } catch (err) {
      if (isAuthError(err)) { rt.update({ busyActionKey: null }); rt.onAuthExpire?.(); return }
      rt.update({ busyActionKey: null, actionError: mapDiscoveryError(err) })
    } finally {
      rt.inFlight.delete(actionKey)
      settleIfIdle(rt)
    }
  })()
  rt.inFlight.set(actionKey, task)
  return task
}

function createPendingSearchTracker(makeId: () => string) {
  let pending: { query: string; expectedRevision: number; requestId: string } | null = null
  return {
    getOrCreate: (query: string, expectedRevision: number): string => {
      if (pending && pending.query === query && pending.expectedRevision === expectedRevision) {
        return pending.requestId
      }
      pending = { query, expectedRevision, requestId: makeId() }
      return pending.requestId
    },
    clear: () => { pending = null },
  }
}

function applyLoadDelta(serverList: CaseAttachment[], delta: PendingLoadDelta): CaseAttachment[] {
  let next = serverList.filter(a => !delta.removedIds.has(a.attachment_id))
  for (const added of delta.added) next = mergeAttachmentList(next, added)
  return next
}

function executeLoadAttachments(rt: ControllerRuntime): Promise<void> {
  const existing = rt.inFlight.get('loadAttachments')
  if (existing) return existing
  const delta: PendingLoadDelta = { added: [], removedIds: new Set<string>() }
  rt.setActiveLoadDelta(delta)
  const task = (async () => {
    rt.update({ isLoadingAttachments: true, attachmentsError: null })
    try {
      const list = await rt.api.listCaseAttachments(rt.patientRef, rt.caseId, rt.getOpts?.())
      rt.update({ attachments: applyLoadDelta(list, delta), isLoadingAttachments: false, attachmentsError: null })
    } catch (err) {
      if (isAuthError(err)) { rt.update({ isLoadingAttachments: false }); rt.onAuthExpire?.(); return }
      rt.update({ isLoadingAttachments: false, attachmentsError: mapDiscoveryError(err) })
    } finally {
      if (rt.activeLoadDelta === delta) rt.setActiveLoadDelta(null)
      rt.inFlight.delete('loadAttachments')
      settleIfIdle(rt)
    }
  })()
  rt.inFlight.set('loadAttachments', task)
  return task
}

function createControllerRuntime(deps: DiscoveryControllerDeps, caseKey: string): ControllerRuntime {
  const makeId = deps.makeRequestId ?? defaultUuid
  const requestIds = new Map<string, string>()
  const searchTracker = createPendingSearchTracker(makeId)
  let activeDelta: PendingLoadDelta | null = null
  let state = createInitialDiscoveryState(caseKey, deps.initialRevision)

  return {
    patientRef: deps.patientRef, caseId: deps.caseId, api: deps.api, getOpts: deps.getOpts,
    onAuthExpire: deps.onAuthExpire, onSettled: deps.onSettled, inFlight: new Map<string, Promise<void>>(),
    getState: () => state,
    update: patch => { state = { ...state, ...patch }; deps.onChange?.(state) },
    getOrCreateRequestId: key => { const id = requestIds.get(key) ?? makeId(); requestIds.set(key, id); return id },
    clearRequestId: key => { requestIds.delete(key) },
    getSearchRequestId: searchTracker.getOrCreate,
    clearPendingSearch: searchTracker.clear,
    get activeLoadDelta() { return activeDelta },
    setActiveLoadDelta: delta => { activeDelta = delta },
  }
}

function applyControllerRevision(rt: ControllerRuntime, rev: number | null): void {
  const state = rt.getState()
  const current = state.revision
  if (rev !== null && current !== null && rev < current) return
  if (rev !== current) rt.clearPendingSearch()
  rt.update({ revision: rev, staleQuery: !!(state.results && rev !== null && state.results.revision !== rev) })
}

export function createDiscoveryController(deps: DiscoveryControllerDeps): DiscoveryController {
  const caseKey = discoveryCaseKey(deps.patientRef, deps.caseId)
  const rt = createControllerRuntime(deps, caseKey)
  return {
    caseKey,
    getState: rt.getState,
    hasInFlight: () => rt.inFlight.size > 0 || rt.getState().isSearching,
    setRevision: rev => applyControllerRevision(rt, rev),
    inspect: item => rt.update({ inspectedItem: item }),
    loadAttachments: () => executeLoadAttachments(rt),
    search: query => executeSearch(rt, query),
    attach: item => executeAttach(rt, item),
    remove: attachment => executeRemove(rt, attachment),
  }
}
