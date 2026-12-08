import { type UnitCapability } from '../../capabilities'
import { scenarios } from '../../data/scenarios'
import { type CaseAssessment } from '../../lib/wire'
import { type CaseStatus, type Client, type ScenarioConfig } from '../../types'
import { type LiveShellSession } from '../live/SessionGate'
import { allExceptionsResolved, EMPTY_LOCAL_CASE_STATE, type LocalCaseState, logActivity } from './caseQueue'
import { CaseQueueColumn } from './CaseQueueColumn'
import { resolveExplicitCaseTransition } from './exceptionStatusTransition'
import { patientForClient } from './patient'
import { PatientProfile } from './PatientProfile'
import { QueueHeader } from './QueueHeader'
import { attachExcerptsOnly } from './reassessment'
import {
  applyPortfolioResolution, makeCriterionActions, nowTime,
  PortfolioResolverLayer, PortfolioWorkspace, usePortfolioSelection, usePortfolioUiState,
} from './splitPortfolioParts'
import { useCaseAssessment } from './useCaseAssessment'
import { resolveDiscoveryCaseKey, useCaseDiscovery } from './useCaseDiscovery'

function usePortfolioAssessments(
  clients: Client[],
  selectedClient: Client | null,
  live: LiveShellSession | undefined,
  assessmentsByScenario: Record<string, CaseAssessment> | undefined,
) {
  const assessmentTarget = selectedClient ?? clients.find(c => c.scenarioId === 'pediatric-esomeprazole') ?? null
  const { assessment: liveAssessment, error: assessmentError } = useCaseAssessment(assessmentTarget, live)
  const effectiveAssessments: Record<string, CaseAssessment> = {
    ...(assessmentsByScenario ?? {}),
    ...(assessmentTarget && liveAssessment ? { [assessmentTarget.scenarioId]: liveAssessment } : {}),
  }
  const selectedAssessment = selectedClient ? effectiveAssessments[selectedClient.scenarioId] ?? null : null
  const expectedCaseKey = resolveDiscoveryCaseKey(selectedClient, live) ?? ''
  const selectedDiscovery = useCaseDiscovery(selectedClient, live, selectedAssessment?.revision ?? null)
  return { effectiveAssessments, selectedAssessment, assessmentError, expectedCaseKey, selectedDiscovery }
}

function PortfolioSelectedView({
  clients, selectedClient, selectedScenario, selectedLocalState, assessments, ui,
  generateCap, live, sourceBodiesByScenario, updateSelected, onOpenCase, onQuickApprove,
  onPayerDecision, onUpdateClientStatus, onInspectInBuild, onSelectClient,
}: {
  clients: Client[]; selectedClient: Client; selectedScenario: ScenarioConfig; selectedLocalState: LocalCaseState
  assessments: ReturnType<typeof usePortfolioAssessments>; ui: ReturnType<typeof usePortfolioUiState>
  generateCap: UnitCapability; live?: LiveShellSession; sourceBodiesByScenario?: Record<string, Record<string, string>>
  updateSelected: (updater: (prev: LocalCaseState) => LocalCaseState) => void
  onOpenCase: (scenarioId: string, status: CaseStatus) => void; onQuickApprove: (scenarioId: string) => void
  onPayerDecision: (scenarioId: string, decision: 'accepted' | 'disputed') => void
  onUpdateClientStatus: (scenarioId: string, status: CaseStatus) => void
  onInspectInBuild?: (scenarioId: string) => void; onSelectClient: (id: number | null) => void
}) {
  const pendingTransition = !assessments.selectedAssessment
    ? resolveExplicitCaseTransition(selectedClient.status, selectedScenario, selectedLocalState)
    : null
  return (
    <PatientProfile
      patient={patientForClient(clients, selectedClient)} scenario={selectedScenario} activeScenarioId={selectedClient.scenarioId}
      clients={clients} onSelectClient={onSelectClient}
      onSelectCase={sid => { const c = clients.find(x => x.scenarioId === sid); if (c) onSelectClient(c.id) }}
      onBackToQueue={() => onSelectClient(null)} onInspectInBuild={onInspectInBuild} assessment={assessments.selectedAssessment}
      workspace={(
        <PortfolioWorkspace
          selectedClient={selectedClient} selectedScenario={selectedScenario} selectedLocalState={selectedLocalState}
          criterionActions={makeCriterionActions(selectedScenario, updateSelected, ui.setResolver)}
          selectedAssessment={assessments.selectedAssessment} assessmentError={assessments.assessmentError}
          selectedSourceBodies={sourceBodiesByScenario?.[selectedClient.scenarioId]} selectedDiscovery={assessments.selectedDiscovery}
          expectedCaseKey={assessments.expectedCaseKey} live={live} generateCap={generateCap} onOpenCase={onOpenCase}
          onQuickApprove={onQuickApprove} onPayerDecision={onPayerDecision}
          onSaveNarrative={t => updateSelected(p => logActivity({ ...p, editedNarrative: t }, { at: nowTime(), action: 'Packet edited inline', detail: 'Unsaved local draft — not validated' }))}
          pendingTransition={pendingTransition}
          onConfirmStatusTransition={() => { if (pendingTransition) onUpdateClientStatus(selectedClient.scenarioId, pendingTransition.nextStatus) }}
          ui={ui}
        />
      )}
    />
  )
}

interface SplitPortfolioProps {
  clients: Client[]
  onOpenCase: (scenarioId: string, status: CaseStatus) => void
  onQuickApprove: (scenarioId: string) => void
  onPayerDecision: (scenarioId: string, decision: 'accepted' | 'disputed') => void
  onUpdateClientStatus: (scenarioId: string, status: CaseStatus) => void
  generateCap: UnitCapability
  live?: LiveShellSession
  onCaseOpenChange?: (open: boolean) => void
  onInspectInBuild?: (scenarioId: string) => void
  activeScenarioOverride?: string | null
  queueResetNonce?: number
  assessmentsByScenario?: Record<string, CaseAssessment>
  sourceBodiesByScenario?: Record<string, Record<string, string>>
}

// Three-column case queue: case list · selected-case workspace · citation
// ground truth. Owns per-case local coordinator state (dispatches/overrides);
// durable case status changes go up through the on* callbacks.
export function SplitPortfolioView(props: SplitPortfolioProps) {
  const { clients, generateCap, live, onCaseOpenChange, onInspectInBuild, assessmentsByScenario, sourceBodiesByScenario } = props
  const sel = usePortfolioSelection(clients, props.activeScenarioOverride, props.queueResetNonce)
  const ui = usePortfolioUiState(sel.selectedId, onCaseOpenChange)
  const selectedClient = sel.matches.find(c => c.id === sel.selectedId) ?? null
  const selectedScenario = selectedClient ? (scenarios[selectedClient.scenarioId] ?? null) : null
  const selectedLocalState = selectedClient ? (ui.caseStates[selectedClient.scenarioId] ?? EMPTY_LOCAL_CASE_STATE) : EMPTY_LOCAL_CASE_STATE
  const assessments = usePortfolioAssessments(clients, selectedClient, live, assessmentsByScenario)
  // Applies local criterion/activity state updates only — case status changes
  // happen exclusively through explicit named user actions (never timers).
  const updateSelected = (updater: (prev: LocalCaseState) => LocalCaseState) => {
    if (selectedClient && selectedScenario) ui.setCaseStates(prev => ({ ...prev, [selectedClient.scenarioId]: updater(prev[selectedClient.scenarioId] ?? EMPTY_LOCAL_CASE_STATE) }))
  }
  const isResolved = (c: Client) => !!scenarios[c.scenarioId] && c.status === 'exception' && allExceptionsResolved(scenarios[c.scenarioId], ui.caseStates[c.scenarioId] ?? EMPTY_LOCAL_CASE_STATE)

  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      {!selectedClient && <QueueHeader clients={clients} />}
      <div className="flex-1 flex overflow-hidden min-h-0">
        {selectedClient && selectedScenario ? (
          <PortfolioSelectedView
            clients={clients} selectedClient={selectedClient} selectedScenario={selectedScenario}
            selectedLocalState={selectedLocalState} assessments={assessments} ui={ui} generateCap={generateCap} live={live}
            sourceBodiesByScenario={sourceBodiesByScenario} updateSelected={updateSelected} onOpenCase={props.onOpenCase}
            onQuickApprove={props.onQuickApprove} onPayerDecision={props.onPayerDecision}
            onUpdateClientStatus={props.onUpdateClientStatus} onInspectInBuild={onInspectInBuild} onSelectClient={sel.setSelectedId}
          />
        ) : (
          <CaseQueueColumn
            clients={clients} groups={sel.groups} search={sel.search} setSearch={sel.setSearch} filterStage={sel.filterStage}
            setFilterStage={sel.setFilterStage} filterUrgency={sel.filterUrgency} setFilterUrgency={sel.setFilterUrgency}
            selectedId={sel.selectedId} onSelect={sel.setSelectedId} isClientExceptionsResolved={isResolved} assessmentsByScenario={assessments.effectiveAssessments}
          />
        )}
      </div>
      <PortfolioResolverLayer
        resolver={ui.resolver} selectedScenario={selectedScenario} selectedAssessment={assessments.selectedAssessment} selectedLocalState={selectedLocalState}
        onAttachOnly={ex => { if (ui.resolver?.mode === 'criterion') { updateSelected(p => attachExcerptsOnly(p, ui.resolver!.mode === 'criterion' ? ui.resolver!.criterion.rule.label : '', ex, nowTime())); ui.setResolver(null) } }}
        onApply={(justification, path, excerpts) => applyPortfolioResolution({ resolver: ui.resolver, selectedClient, selectedScenario, justification, path, excerpts, updateSelected, onPayerDecision: props.onPayerDecision, setActiveTab: ui.setActiveTab, setResolver: ui.setResolver })}
        onClose={() => ui.setResolver(null)}
      />
    </div>
  )
}
