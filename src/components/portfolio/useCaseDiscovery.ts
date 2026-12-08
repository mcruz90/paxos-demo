import { useEffect, useMemo, useRef, useState } from 'react'
import * as api from '../../lib/api'
import type { LiveShellSession } from '../live/SessionGate'
import { createInitialDiscoveryState, discoveryCaseKey, type DiscoveryState } from './caseDiscovery'
import {
  createDiscoveryCache, selectVisibleDiscoverySnapshot, type DiscoveryCache, type DiscoverySnapshot,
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

export function useDiscoveryCache(live?: LiveShellSession, sharedCache?: DiscoveryCache): DiscoveryCache {
  const csrfRef = useRef(live?.csrfToken)
  const onExpireRef = useRef(live?.onExpire)

  useEffect(() => {
    csrfRef.current = live?.csrfToken
    onExpireRef.current = live?.onExpire
  }, [live])

  const localCache = useMemo(
    () => (sharedCache ? null : createDiscoveryCache({
      api,
      getOpts: () => (csrfRef.current ? { csrfToken: csrfRef.current } : undefined),
      onAuthExpire: () => onExpireRef.current?.(),
    })),
    // Recreate local discovery cache whenever session token changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sharedCache, live?.csrfToken],
  )

  useEffect(() => () => localCache?.clear(), [localCache])
  return sharedCache ?? localCache!
}

function buildDiscoveryRailProps(opts: {
  activeKey: string
  patientRef: string
  caseId: string
  visibleState: DiscoveryState
  visibleQuery: string
  assessmentRevision: number | null
  cache: DiscoveryCache
  setLocalQuery: (q: string) => void
}): CaseDiscoveryRailProps {
  const getCtrl = () => opts.cache.getController(opts.patientRef, opts.caseId, opts.assessmentRevision)
  return {
    caseKey: opts.activeKey,
    queryInput: opts.visibleQuery,
    setQueryInput: q => { opts.cache.setQueryInput(opts.activeKey, q); opts.setLocalQuery(q) },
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

  useEffect(() => {
    const publish = (state: DiscoveryState) =>
      setSnapshot({ cache, state, query: cache.getQueryInput(activeKey) })
    const unsubscribe = cache.subscribe(next => {
      if (activeKey && next.caseKey === activeKey) publish(next)
    })
    if (!activeKey || !patientRef || !caseId) {
      cache.deactivate()
      publish(createInitialDiscoveryState())
      return unsubscribe
    }
    publish(cache.activate({ patientRef, caseId, revision: rev }))
    return () => { unsubscribe(); cache.deactivateIfActive(activeKey) }
    // Revision updates are applied via the dedicated setRevision effect below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cache, activeKey, patientRef, caseId])

  useEffect(() => {
    if (activeKey && rev !== null) cache.setRevision(activeKey, rev)
  }, [cache, activeKey, rev])

  if (!activeKey || !patientRef || !caseId) return undefined
  const { state: visibleState, query: visibleQuery } =
    selectVisibleDiscoverySnapshot(snapshot, activeKey, cache, rev)
  if (visibleState.caseKey !== activeKey) return undefined
  return buildDiscoveryRailProps({
    activeKey, patientRef, caseId, visibleState, visibleQuery, assessmentRevision: rev, cache,
    setLocalQuery: query => setSnapshot({ cache, state: cache.peekState(activeKey, rev), query }),
  })
}
