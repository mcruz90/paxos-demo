import { useCallback, useEffect, useRef, useState } from 'react'
import * as api from '../../lib/api'
import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import type { LiveShellSession } from '../live/SessionGate'
import {
  createLiveCaseQueueController,
  type LiveCaseQueueController,
  type LiveCaseQueueControllerState,
} from './liveCaseQueueController'

export interface LiveCaseQueueState extends LiveCaseQueueControllerState {
  items: CaseListItem[]
  assessmentsByCaseId: Record<string, CaseAssessment>
  assessmentErrorsByCaseId: Record<string, string>
  loadMore: () => Promise<void>
  refresh: () => Promise<void>
}

export function useLiveCaseQueue(live: LiveShellSession): LiveCaseQueueState {
  const onExpireRef = useRef(live.onExpire)
  onExpireRef.current = live.onExpire
  const controllerRef = useRef<LiveCaseQueueController | null>(null)

  const [state, setState] = useState<LiveCaseQueueControllerState>({
    items: [],
    nextCursor: null,
    assessmentsByCaseId: {},
    assessmentErrorsByCaseId: {},
    loading: true,
    loadingMore: false,
    error: null,
  })

  useEffect(() => {
    const controller = createLiveCaseQueueController({
      api,
      onAuthExpire: () => onExpireRef.current(),
      onChange: setState,
    })
    controllerRef.current = controller
    void controller.loadFirstPage()
    return () => {
      if (controllerRef.current === controller) controllerRef.current = null
      controller.dispose()
    }
  }, [])

  const loadMore = useCallback(() => controllerRef.current?.loadMore() ?? Promise.resolve(), [])
  const refresh = useCallback(() => controllerRef.current?.refresh() ?? Promise.resolve(), [])

  return {
    ...state,
    loadMore,
    refresh,
  }
}
