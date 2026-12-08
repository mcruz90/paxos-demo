import { useEffect, useState } from 'react'
import { type UnitCapability } from '../../capabilities'
import { resolvePatientContext } from '../../data/patientContext'
import { type CaseAssessment } from '../../lib/wire'
import { type CaseStatus, type Client, type CriterionResult, type ScenarioConfig } from '../../types'
import { type LiveShellSession } from '../live/SessionGate'
import { guardDiscoveryForCase } from './caseDiscoveryCache'
import {
  type AttachedExcerpt, type LocalCaseState, type StageFilter, type UrgencyFilter,
  buildDispatchArtifact, filterClients, groupByAction, logActivity,
} from './caseQueue'
import { type CriterionActions } from './CriterionRow'
import type { CaseDiscoveryRailProps } from './DiscoveryEvidencePanel'
import { EvidencePane, type EvidenceRailView } from './EvidencePane'
import { buildCriterionResolverContext, buildDisputeResolverContext } from './exceptionResolver'
import { ExceptionResolverModal, type ResolutionPath } from './ExceptionResolverModal'
import { type resolveExplicitCaseTransition } from './exceptionStatusTransition'
import { PreviewPane, type PreviewTab } from './PreviewPane'
import { reassessCriterionWithDelta } from './reassessment'
import { phiFromContext } from './redaction'

export type ResolverState = { mode: 'criterion'; criterion: CriterionResult; initialPath?: ResolutionPath } | { mode: 'dispute' } | null
export const nowTime = () => new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })

export function usePortfolioSelection(
  clients: Client[],
  activeScenarioOverride: string | null | undefined,
  queueResetNonce: number | undefined,
) {
  const [search, setSearch] = useState('')
  const [filterStage, setFilterStage] = useState<StageFilter>('all')
  const [filterUrgency, setFilterUrgency] = useState<UrgencyFilter>('all')
  const [selectedId, setSelectedId] = useState<number | null>(() =>
    typeof activeScenarioOverride === 'string'
      ? clients.find(c => c.scenarioId === activeScenarioOverride)?.id ?? null
      : null,
  )
  useEffect(() => {
    if (activeScenarioOverride === undefined) return
    if (activeScenarioOverride === null) { setSelectedId(null); return }
    const hit = clients.find(c => c.scenarioId === activeScenarioOverride)
    if (hit) setSelectedId(hit.id)
  }, [activeScenarioOverride]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (queueResetNonce) setSelectedId(null) }, [queueResetNonce])
  const matches = filterClients(clients, search, filterStage, filterUrgency)
  const groups = groupByAction(matches)
  useEffect(() => {
    if (selectedId !== null && !matches.find(c => c.id === selectedId)) setSelectedId(groups[0]?.rows[0]?.id ?? null)
  }, [search, filterStage, filterUrgency, clients]) // eslint-disable-line react-hooks/exhaustive-deps
  return { search, setSearch, filterStage, setFilterStage, filterUrgency, setFilterUrgency, selectedId, setSelectedId, matches, groups }
}

export function usePortfolioUiState(selectedId: number | null, onCaseOpenChange?: (open: boolean) => void) {
  const [caseStates, setCaseStates] = useState<Record<string, LocalCaseState>>({})
  const [showCitations, setShowCitations] = useState(true)
  const [activeCiteIndex, setActiveCiteIndex] = useState<number | null>(null)
  const [citeView, setCiteView] = useState<EvidenceRailView>('source')
  const [activeDocId, setActiveDocId] = useState<string | null>(null)
  const [resolver, setResolver] = useState<ResolverState>(null)
  const [activeTab, setActiveTab] = useState<PreviewTab>('checklist')

  // Switching cases resets per-case tabs & highlights cleanly.
  useEffect(() => {
    setActiveCiteIndex(null); setActiveTab('checklist'); setCiteView('source')
    setActiveDocId(null); setResolver(null); onCaseOpenChange?.(selectedId !== null)
  }, [selectedId]) // eslint-disable-line react-hooks/exhaustive-deps

  return {
    caseStates, setCaseStates, showCitations, setShowCitations, activeCiteIndex, setActiveCiteIndex,
    citeView, setCiteView, activeDocId, setActiveDocId, resolver, setResolver, activeTab, setActiveTab,
  }
}

function dispatchWithLog(scenario: ScenarioConfig | null, prev: LocalCaseState, rule: string): LocalCaseState {
  const criterion = scenario?.criteriaResults.find(c => c.rule.label === rule)
  const next: LocalCaseState = { ...prev, pendingDispatch: prev.pendingDispatch.filter(r => r !== rule), dispatched: [...prev.dispatched, rule] }
  if (!criterion || !scenario) return next
  return logActivity(next, {
    at: nowTime(), action: 'Workflow dispatched',
    detail: `${criterion.workflowPlan?.channel ?? 'outbound'} → ${criterion.workflowPlan?.recipient ?? 'provider'} · ${rule}`,
    artifact: buildDispatchArtifact(scenario, criterion),
  })
}

export function makeCriterionActions(
  scenario: ScenarioConfig | null,
  updateSelected: (updater: (prev: LocalCaseState) => LocalCaseState) => void,
  setResolver: (r: ResolverState) => void,
): CriterionActions {
  return {
    stageDispatch: rule => updateSelected(prev => ({ ...prev, pendingDispatch: [...prev.pendingDispatch, rule] })),
    cancelDispatch: rule => updateSelected(prev => ({ ...prev, pendingDispatch: prev.pendingDispatch.filter(r => r !== rule) })),
    confirmDispatch: rule => updateSelected(prev => dispatchWithLog(scenario, prev, rule)),
    startOverride: (rule, text) => updateSelected(prev => ({ ...prev, pendingOverride: rule, overrideInput: text })),
    cancelOverride: () => updateSelected(prev => ({ ...prev, pendingOverride: null, overrideInput: '' })),
    applyOverride: rule => updateSelected(prev => logActivity(
      { ...prev, pendingOverride: null, overrideInput: '', overrides: { ...prev.overrides, [rule]: prev.overrideInput } },
      { at: nowTime(), action: 'Finding overridden', detail: `${rule} — "${prev.overrideInput}"` },
    )),
    setOverrideInput: txt => updateSelected(prev => ({ ...prev, overrideInput: txt })),
    openResolver: (criterion, initialPath) => setResolver({ mode: 'criterion', criterion, initialPath }),
  }
}

export function applyPortfolioResolution(opts: {
  resolver: ResolverState; selectedClient: Client | null; selectedScenario: ScenarioConfig | null
  justification: string; path: ResolutionPath; excerpts: AttachedExcerpt[]
  updateSelected: (updater: (prev: LocalCaseState) => LocalCaseState) => void
  onPayerDecision: (scenarioId: string, decision: 'accepted' | 'disputed') => void
  setActiveTab: (t: PreviewTab) => void; setResolver: (r: ResolverState) => void
}) {
  if (!opts.resolver || !opts.selectedClient) return
  if (opts.resolver.mode === 'criterion') {
    const crit = opts.resolver.criterion
    opts.updateSelected(prev => opts.path === 'workflow'
      ? dispatchWithLog(opts.selectedScenario, prev, crit.rule.label)
      : reassessCriterionWithDelta(prev, crit, opts.excerpts, opts.justification, nowTime()))
  } else {
    opts.updateSelected(prev => logActivity(prev, {
      at: nowTime(), action: 'Partial approval disputed',
      detail: 'Round-2 evidence packet assembled', artifact: { title: 'Dispute evidence packet', body: opts.justification },
    }))
    opts.onPayerDecision(opts.selectedClient.scenarioId, 'disputed')
    opts.setActiveTab('letter')
  }
  opts.setResolver(null)
}

export function PortfolioResolverLayer({
  resolver, selectedScenario, selectedAssessment, selectedLocalState, onAttachOnly, onApply, onClose,
}: {
  resolver: ResolverState; selectedScenario: ScenarioConfig | null; selectedAssessment: CaseAssessment | null
  selectedLocalState: LocalCaseState; onAttachOnly: (excerpts: AttachedExcerpt[]) => void
  onApply: (justification: string, path: ResolutionPath, excerpts: AttachedExcerpt[]) => void; onClose: () => void
}) {
  const resolverCtx = resolver && selectedScenario
    ? resolver.mode === 'criterion'
      ? buildCriterionResolverContext(selectedScenario, resolver.criterion, selectedAssessment)
      : buildDisputeResolverContext(selectedScenario)
    : null
  if (!resolverCtx) return null
  return (
    <ExceptionResolverModal
      ctx={resolverCtx}
      applyLabel={resolver?.mode === 'dispute' ? 'Attach Evidence & Dispute' : 'Apply Resolution'}
      initialAttached={resolver?.mode === 'criterion' ? (selectedLocalState.attachedExcerpts?.[resolver.criterion.rule.label] ?? []) : []}
      initialPath={resolver?.mode === 'criterion' ? resolver.initialPath : undefined}
      onAttachOnly={resolver?.mode === 'criterion' ? onAttachOnly : undefined}
      onApply={onApply} onClose={onClose}
    />
  )
}

export function PortfolioWorkspace({
  selectedClient, selectedScenario, selectedLocalState, criterionActions, selectedAssessment, assessmentError,
  selectedSourceBodies, selectedDiscovery, expectedCaseKey, live, generateCap,
  onOpenCase, onQuickApprove, onPayerDecision, onSaveNarrative, pendingTransition, onConfirmStatusTransition, ui,
}: {
  selectedClient: Client | null; selectedScenario: ScenarioConfig | null; selectedLocalState: LocalCaseState
  criterionActions: CriterionActions; selectedAssessment: CaseAssessment | null; assessmentError: string | null
  selectedSourceBodies?: Record<string, string>; selectedDiscovery?: CaseDiscoveryRailProps; expectedCaseKey: string
  live?: LiveShellSession; generateCap: UnitCapability
  onOpenCase: (scenarioId: string, status: CaseStatus) => void; onQuickApprove: (scenarioId: string) => void
  onPayerDecision: (scenarioId: string, decision: 'accepted' | 'disputed') => void; onSaveNarrative: (text: string) => void
  pendingTransition: ReturnType<typeof resolveExplicitCaseTransition>; onConfirmStatusTransition: () => void
  ui: ReturnType<typeof usePortfolioUiState>
}) {
  const guardedDiscovery = guardDiscoveryForCase(selectedDiscovery, expectedCaseKey)
  return (
    <>
      <div className="flex-1 flex overflow-hidden min-w-0">
        <PreviewPane
          client={selectedClient} scenario={selectedScenario} localState={selectedLocalState} actions={criterionActions}
          onOpenCase={onOpenCase} onQuickApprove={onQuickApprove} onPayerDecision={onPayerDecision} onSaveNarrative={onSaveNarrative}
          pendingTransition={pendingTransition} onConfirmStatusTransition={onConfirmStatusTransition}
          selectedCiteIndex={ui.activeCiteIndex} onSelectCiteIndex={ui.setActiveCiteIndex} activeTab={ui.activeTab} setActiveTab={ui.setActiveTab}
          activeDocId={ui.activeDocId} onViewDoc={id => { ui.setActiveDocId(id); ui.setCiteView('source'); ui.setShowCitations(() => true) }}
          onOpenDisputeResolver={selectedScenario?.round2Appeal ? () => ui.setResolver({ mode: 'dispute' }) : undefined}
          generateCap={generateCap} live={live} assessment={selectedAssessment} assessmentError={assessmentError}
        />
      </div>
      {selectedScenario && (
        <EvidencePane
          scenario={selectedScenario} phi={selectedClient ? phiFromContext(resolvePatientContext(selectedScenario, selectedClient)) : null}
          showCitations={ui.showCitations} onToggleCitations={() => ui.setShowCitations(v => !v)} citeView={ui.citeView} setCiteView={ui.setCiteView}
          activeCiteIndex={ui.activeCiteIndex} onSelectCiteIndex={ui.setActiveCiteIndex} activeDocId={ui.activeDocId} onSelectDoc={ui.setActiveDocId}
          assessment={selectedAssessment} sourceBodies={selectedSourceBodies} discovery={guardedDiscovery} expectedCaseKey={expectedCaseKey}
        />
      )}
    </>
  )
}
