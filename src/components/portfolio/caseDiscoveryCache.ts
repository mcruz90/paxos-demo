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
  maxEntries?: number
}

const DEFAULT_MAX_CACHED_CASES = 25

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
  if (!discovery || !discovery.caseKey || !expectedCaseKey) return undefined
  if (discovery.caseKey !== expectedCaseKey) return undefined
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

function touchMapEntry<V>(map: Map<string, V>, key: string): void {
  if (!map.has(key)) return
  const value = map.get(key)!
  map.delete(key)
  map.set(key, value)
}

function isEvictableCase(
  key: string,
  activeKey: string,
  protectedKey: string | undefined,
  controllers: Map<string, DiscoveryController>,
): boolean {
  if (key === activeKey || key === protectedKey) return false
  return !(controllers.get(key)?.hasInFlight() ?? false)
}

function evictOverflowCases(
  controllers: Map<string, DiscoveryController>,
  queries: Map<string, string>,
  maxEntries: number,
  activeKey: string,
  protectedKey?: string,
): void {
  for (const key of controllers.keys()) {
    if (controllers.size <= maxEntries) break
    if (!isEvictableCase(key, activeKey, protectedKey, controllers)) continue
    controllers.delete(key)
    queries.delete(key)
  }
  for (const key of queries.keys()) {
    if (queries.size <= maxEntries) break
    if (!isEvictableCase(key, activeKey, protectedKey, controllers)) continue
    queries.delete(key)
  }
}

function activateTargetOnCache(
  target: DiscoveryCacheTarget | null,
  setActiveKey: (key: string) => void,
  getController: DiscoveryCache['getController'],
): DiscoveryState {
  if (!target || !target.patientRef || !target.caseId) {
    setActiveKey('')
    return createInitialDiscoveryState()
  }
  const key = discoveryCaseKey(target.patientRef, target.caseId)
  setActiveKey(key)
  const ctrl = getController(target.patientRef, target.caseId, target.revision)
  if (target.revision !== null) ctrl.setRevision(target.revision)
  void ctrl.loadAttachments()
  return ctrl.getState()
}

function createControllerLookup(opts: {
  deps: DiscoveryCacheDeps
  controllers: Map<string, DiscoveryController>
  queries: Map<string, string>
  notifyIfActive: (expectedKey: string, nextState: DiscoveryState) => void
  evictOverflow: (protectedKey?: string) => void
}): DiscoveryCache['getController'] {
  return (patientRef, caseId, initialRevision = null) => {
    const key = discoveryCaseKey(patientRef, caseId)
    const existing = opts.controllers.get(key)
    if (existing) {
      touchMapEntry(opts.controllers, key)
      touchMapEntry(opts.queries, key)
      return existing
    }
    const created = createDiscoveryController({
      patientRef, caseId, initialRevision, api: opts.deps.api,
      getOpts: opts.deps.getOpts, makeRequestId: opts.deps.makeRequestId, onAuthExpire: opts.deps.onAuthExpire,
      onChange: nextState => opts.notifyIfActive(key, nextState),
      onSettled: () => opts.evictOverflow(),
    })
    opts.controllers.set(key, created)
    opts.evictOverflow(key)
    return created
  }
}

export function createDiscoveryCache(deps: DiscoveryCacheDeps): DiscoveryCache {
  const controllers = new Map<string, DiscoveryController>()
  const queries = new Map<string, string>()
  const listeners = new Set<(state: DiscoveryState) => void>()
  const maxEntries = Math.max(1, deps.maxEntries ?? DEFAULT_MAX_CACHED_CASES)
  let activeKey = ''

  const evictOverflow = (protectedKey?: string) =>
    evictOverflowCases(controllers, queries, maxEntries, activeKey, protectedKey)
  const notifyIfActive = (expectedKey: string, nextState: DiscoveryState) => {
    if (!activeKey || nextState.caseKey !== expectedKey || nextState.caseKey !== activeKey) return
    for (const listener of listeners) listener(nextState)
  }
  const getController = createControllerLookup({ deps, controllers, queries, notifyIfActive, evictOverflow })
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
    setQueryInput: (caseKey, query) => {
      if (!caseKey) return
      queries.set(caseKey, query)
      touchMapEntry(queries, caseKey)
      touchMapEntry(controllers, caseKey)
      evictOverflow(caseKey)
    },
    setRevision: (caseKey, revision) => { controllers.get(caseKey)?.setRevision(revision) },
    activate: target => activateTargetOnCache(target, k => { activeKey = k; if (!k) evictOverflow() }, getController),
    deactivate: () => { activeKey = ''; evictOverflow() },
    deactivateIfActive: caseKey => { if (activeKey === caseKey) { activeKey = ''; evictOverflow() } },
    subscribe: listener => { listeners.add(listener); return () => { listeners.delete(listener) } },
    clear: () => { activeKey = ''; controllers.clear(); queries.clear(); listeners.clear() },
    size: () => controllers.size,
  }
}

export function bindDiscoveryTarget(
  cache: DiscoveryCache,
  target: DiscoveryCacheTarget | null,
  publish: (snapshot: DiscoverySnapshot) => void,
): () => void {
  const activeKey = target && target.patientRef && target.caseId
    ? discoveryCaseKey(target.patientRef, target.caseId)
    : ''
  const emit = (state: DiscoveryState) =>
    publish({ cache, state, query: cache.getQueryInput(activeKey) })
  const unsubscribe = cache.subscribe(next => {
    if (activeKey && next.caseKey === activeKey) emit(next)
  })
  if (!activeKey || !target) {
    cache.deactivate()
    emit(createInitialDiscoveryState())
    return unsubscribe
  }
  emit(cache.activate(target))
  return () => {
    unsubscribe()
    cache.deactivateIfActive(activeKey)
  }
}

export function syncDiscoveryRevision(
  cache: DiscoveryCache,
  activeKey: string,
  revision: number | null,
): void {
  if (activeKey && revision !== null) cache.setRevision(activeKey, revision)
}

export function setDiscoveryLocalQuery(
  cache: DiscoveryCache,
  activeKey: string,
  revision: number | null,
  query: string,
  publish: (snapshot: DiscoverySnapshot) => void,
): void {
  if (!activeKey) return
  cache.setQueryInput(activeKey, query)
  publish({ cache, state: cache.peekState(activeKey, revision), query: cache.getQueryInput(activeKey) })
}
