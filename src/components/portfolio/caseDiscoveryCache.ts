import type { RequestOpts } from '../../lib/api'
import {
  createDiscoveryController,
  createInitialDiscoveryState,
  discoveryCaseKey,
  type DiscoveryApiDeps,
  type DiscoveryController,
  type DiscoveryState,
} from './caseDiscovery'

export interface DiscoveryCacheTarget {
  patientRef: string
  caseId: string
  revision: number | null
}

export interface DiscoveryCacheDeps {
  api: DiscoveryApiDeps
  getOpts?: () => RequestOpts | undefined
  makeRequestId?: () => string
  onAuthExpire?: () => void
}

export interface DiscoveryCache {
  getController: (patientRef: string, caseId: string, initialRevision?: number | null) => DiscoveryController
  getActiveKey: () => string
  peekState: (caseKey: string, revision?: number | null) => DiscoveryState
  getQueryInput: (caseKey: string) => string
  setQueryInput: (caseKey: string, query: string) => void
  setRevision: (caseKey: string, revision: number | null) => void
  activate: (target: DiscoveryCacheTarget | null) => DiscoveryState
  deactivate: () => void
  deactivateIfActive: (caseKey: string) => void
  subscribe: (listener: (state: DiscoveryState) => void) => () => void
  clear: () => void
  size: () => number
}

export interface DiscoverySnapshot {
  cache: DiscoveryCache
  state: DiscoveryState
  query: string
}

function projectWithRevision(state: DiscoveryState, revision: number | null): DiscoveryState {
  if (revision === null) return state
  if (state.revision !== null && revision <= state.revision) return state
  return {
    ...state,
    revision,
    staleQuery: !!(state.results && state.results.revision !== revision),
  }
}

export function guardDiscoveryForCase<T extends { caseKey?: string }>(
  discovery: T | undefined,
  expectedCaseKey: string | undefined,
): T | undefined {
  if (!discovery || !discovery.caseKey) return undefined
  if (expectedCaseKey !== undefined && discovery.caseKey !== expectedCaseKey) return undefined
  return discovery
}

export function selectVisibleDiscoverySnapshot(
  snapshot: DiscoverySnapshot,
  activeKey: string,
  cache: DiscoveryCache,
  revision: number | null,
): DiscoverySnapshot {
  if (snapshot.cache === cache && snapshot.state.caseKey === activeKey) {
    return { ...snapshot, state: projectWithRevision(snapshot.state, revision) }
  }
  return { cache, state: cache.peekState(activeKey, revision), query: cache.getQueryInput(activeKey) }
}

function activateTargetOnCache(
  target: DiscoveryCacheTarget | null,
  setActiveKey: (key: string) => void,
  getController: DiscoveryCache['getController'],
): DiscoveryState {
  if (!target) {
    setActiveKey('')
    return createInitialDiscoveryState()
  }
  const key = discoveryCaseKey(target.patientRef, target.caseId)
  setActiveKey(key)
  const ctrl = getController(target.patientRef, target.caseId, target.revision)
  if (target.revision !== null) ctrl.setRevision(target.revision)
  const cur = ctrl.getState()
  if (!ctrl.hasLoadedAttachments() && !cur.isLoadingAttachments && !cur.busyActionKey) {
    void ctrl.loadAttachments()
  }
  return ctrl.getState()
}

export function createDiscoveryCache(deps: DiscoveryCacheDeps): DiscoveryCache {
  const controllers = new Map<string, DiscoveryController>()
  const queries = new Map<string, string>()
  const listeners = new Set<(state: DiscoveryState) => void>()
  let activeKey = ''

  const notifyIfActive = (expectedKey: string, nextState: DiscoveryState) => {
    if (!activeKey || nextState.caseKey !== expectedKey || nextState.caseKey !== activeKey) return
    for (const listener of listeners) listener(nextState)
  }

  const getController: DiscoveryCache['getController'] = (patientRef, caseId, initialRevision = null) => {
    const key = discoveryCaseKey(patientRef, caseId)
    const existing = controllers.get(key)
    if (existing) return existing
    const created = createDiscoveryController({
      patientRef, caseId, initialRevision, api: deps.api,
      getOpts: deps.getOpts, makeRequestId: deps.makeRequestId, onAuthExpire: deps.onAuthExpire,
      onChange: nextState => notifyIfActive(key, nextState),
    })
    controllers.set(key, created)
    return created
  }

  const peekState: DiscoveryCache['peekState'] = (caseKey, revision = null) => {
    if (!caseKey) return createInitialDiscoveryState()
    const ctrl = controllers.get(caseKey)
    return ctrl ? projectWithRevision(ctrl.getState(), revision) : createInitialDiscoveryState(caseKey, revision)
  }

  return {
    getController,
    getActiveKey: () => activeKey,
    peekState,
    getQueryInput: caseKey => queries.get(caseKey) ?? '',
    setQueryInput: (caseKey, query) => { if (caseKey) queries.set(caseKey, query) },
    setRevision: (caseKey, revision) => { controllers.get(caseKey)?.setRevision(revision) },
    activate: target => activateTargetOnCache(target, k => { activeKey = k }, getController),
    deactivate: () => { activeKey = '' },
    deactivateIfActive: caseKey => { if (activeKey === caseKey) activeKey = '' },
    subscribe: listener => { listeners.add(listener); return () => { listeners.delete(listener) } },
    clear: () => { activeKey = ''; controllers.clear(); queries.clear(); listeners.clear() },
    size: () => controllers.size,
  }
}
