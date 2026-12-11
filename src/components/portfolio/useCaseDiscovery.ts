import { useEffect, useMemo, useRef, useState } from 'react'
import * as api from '../../lib/api'
import type { LiveShellSession } from '../live/SessionGate'
import { discoveryCaseKey, type DiscoveryState } from './caseDiscovery'
import {
  bindDiscoveryTarget,
  createDiscoveryCache,
  selectVisibleDiscoverySnapshot,
  setDiscoveryLocalQuery,
  syncDiscoveryRevision,
  type DiscoveryCache,
  type DiscoveryCacheDeps,
  type DiscoverySnapshot,
} from './caseDiscoveryCache'
import type { CaseDiscoveryRailProps } from './DiscoveryEvidencePanel'
import { type BackendCaseTarget, resolveBackendCaseId } from './useCaseAssessment'

export function resolveDiscoveryCaseKey(
  target: BackendCaseTarget,
  live?: LiveShellSession,
): string | undefined {
  const caseId = resolveBackendCaseId(target)
  const patientRef = target?.patientRef
  return live && patientRef && caseId ? discoveryCaseKey(patientRef, caseId) : undefined
}

export function createSessionDiscoveryCache(opts: {
  getCsrfToken: () => string | undefined
  getOnExpire: () => (() => void) | undefined
  apiDeps?: DiscoveryCacheDeps['api']
  makeRequestId?: () => string
}): DiscoveryCache {
  return createDiscoveryCache({
    api: opts.apiDeps ?? api,
    getOpts: () => {
      const token = opts.getCsrfToken()
      return token ? { csrfToken: token } : undefined
    },
    makeRequestId: opts.makeRequestId,
    onAuthExpire: () => opts.getOnExpire()?.(),
  })
}

export function useDiscoveryCache(live?: LiveShellSession, sharedCache?: DiscoveryCache): DiscoveryCache {
  const onExpireRef = useRef(live?.onExpire)
  useEffect(() => {
    onExpireRef.current = live?.onExpire
  }, [live?.onExpire])

  const csrfToken = live?.csrfToken
  const localCache = useMemo(
    () => (sharedCache ? null : createSessionDiscoveryCache({
      getCsrfToken: () => csrfToken,
      getOnExpire: () => onExpireRef.current,
    })),
    [sharedCache, csrfToken],
  )

  useEffect(() => () => localCache?.clear(), [localCache])
  return sharedCache ?? localCache!
}

export function buildDiscoveryRailProps(opts: {
  activeKey: string
  patientRef: string
  caseId: string
  visibleState: DiscoveryState
  visibleQuery: string
  assessmentRevision: number | null
  cache: DiscoveryCache
  publish: (snapshot: DiscoverySnapshot) => void
}): CaseDiscoveryRailProps {
  const getCtrl = () => opts.cache.getController(opts.patientRef, opts.caseId, opts.assessmentRevision)
  return {
    caseKey: opts.activeKey,
    queryInput: opts.visibleQuery,
    setQueryInput: q => setDiscoveryLocalQuery(opts.cache, opts.activeKey, opts.assessmentRevision, q, opts.publish),
    results: opts.visibleState.results,
    attachments: opts.visibleState.attachments,
    attachmentsError: opts.visibleState.attachmentsError,
    discoveryError: opts.visibleState.discoveryError,
    actionError: opts.visibleState.actionError,
    isSearching: opts.visibleState.isSearching,
    isLoadingAttachments: opts.visibleState.isLoadingAttachments,
    busyActionKey: opts.visibleState.busyActionKey,
    inspectedItem: opts.visibleState.inspectedItem,
    staleQuery: opts.visibleState.staleQuery,
    onInspectItem: item => getCtrl().inspect(item),
    onSearch: q => getCtrl().search(q ?? opts.visibleQuery),
    onAttach: item => getCtrl().attach(item),
    onRemove: att => getCtrl().remove(att),
  }
}

export function useCaseDiscovery(
  target: BackendCaseTarget,
  live?: LiveShellSession,
  assessmentRevision?: number | null,
  sharedCache?: DiscoveryCache,
): CaseDiscoveryRailProps | undefined {
  const caseId = resolveBackendCaseId(target)
  const patientRef = target?.patientRef
  const activeKey = live && patientRef && caseId ? discoveryCaseKey(patientRef, caseId) : ''
  const rev = assessmentRevision ?? null
  const cache = useDiscoveryCache(live, sharedCache)
  const [snapshot, setSnapshot] = useState<DiscoverySnapshot>(() => ({
    cache,
    state: cache.peekState(activeKey, rev),
    query: cache.getQueryInput(activeKey),
  }))

  useEffect(
    () => bindDiscoveryTarget(
      cache,
      activeKey && patientRef && caseId ? { patientRef, caseId, revision: rev } : null,
      setSnapshot,
    ),
    // Revision updates are applied via the dedicated syncDiscoveryRevision effect below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [cache, activeKey, patientRef, caseId],
  )

  useEffect(() => {
    syncDiscoveryRevision(cache, activeKey, rev)
  }, [cache, activeKey, rev])

  if (!activeKey || !patientRef || !caseId) return undefined
  const { state: visibleState, query: visibleQuery } =
    selectVisibleDiscoverySnapshot(snapshot, activeKey, cache, rev)
  if (visibleState.caseKey !== activeKey) return undefined
  return buildDiscoveryRailProps({
    activeKey, patientRef, caseId, visibleState, visibleQuery, assessmentRevision: rev, cache, publish: setSnapshot,
  })
}
