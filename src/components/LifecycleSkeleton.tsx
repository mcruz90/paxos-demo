import { JustPublishedBanner, SandboxPromotionBar, useVersioned, VersionHistoryPanel } from './versioning'
import {
  computeSkeletonDeltas, groupStagesIntoPhases, LIFECYCLE_HISTORY, type LifecycleSkeletonData,
  type LifecycleStage, swapStages,
} from './lifecycleSkeletonData'
import { LifecycleFlowchart, LifecycleStageEditor, SkeletonHeader } from './LifecycleSkeletonViews'

export {
  computeSkeletonDeltas, LIFECYCLE_HISTORY, LIFECYCLE_SKELETON_V1, NODES,
  type LifecycleSkeletonData, type LifecycleStage,
} from './lifecycleSkeletonData'

export function LifecycleSkeleton() {
  const {
    versions, experiments, editing, draft, setDraft, changeNote, setChangeNote,
    showHistory, setShowHistory, justPublished, latest, current, startEdit, promote, discardExperiment, revertTo,
  } = useVersioned<LifecycleSkeletonData>(LIFECYCLE_HISTORY)
  const data = editing && draft ? draft : current
  const deltas = editing && draft ? computeSkeletonDeltas(current, draft) : []

  const setStages = (stages: LifecycleStage[]) => setDraft(d => d ? { ...d, stages } : d)
  const updateStage = (i: number, patch: Partial<LifecycleStage>) => setStages(data.stages.map((s, j) => j === i ? { ...s, ...patch } : s))
  const moveStage = (i: number, dir: -1 | 1) => setStages(swapStages(data.stages, i, dir))
  const removeStage = (i: number) => setStages(data.stages.filter((_, j) => j !== i))
  const addStage = () => setStages([...data.stages, { key: `stage-${Date.now()}`, name: '', node: 'Intake', role: '', gates: [], fields: [] }])

  return (
    <div id="tour-skeleton">
      <SkeletonHeader version={latest.version} editing={editing} onToggleHistory={() => setShowHistory(s => !s)} onEdit={startEdit} />
      {justPublished !== null && !editing && <div className="my-3"><JustPublishedBanner version={justPublished} scope="The updated lifecycle is live across every deployment." /></div>}
      {editing ? (
        <LifecycleStageEditor stages={data.stages} onUpdate={updateStage} onMove={moveStage} onRemove={removeStage} onAdd={addStage} />
      ) : (
        <LifecycleFlowchart phases={groupStagesIntoPhases(data.stages)} />
      )}
      {editing && (
        <div className="mt-4">
          <SandboxPromotionBar deltas={deltas} changeNote={changeNote} setChangeNote={setChangeNote} onPromote={results => promote(deltas, results)} onDiscard={discardExperiment} />
        </div>
      )}
      {showHistory && (
        <div className="mt-4">
          <VersionHistoryPanel title="PA Case Skeleton" versions={versions} latestVersion={latest.version} editing={editing} onRevert={v => revertTo(v, computeSkeletonDeltas)} experiments={experiments} />
        </div>
      )}
    </div>
  )
}
