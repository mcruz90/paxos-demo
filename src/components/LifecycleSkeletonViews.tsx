import { ArrowDown, ArrowUp, ArrowRight, Plus, ShieldCheck, GitBranch, RefreshCw } from 'lucide-react'
import { IllustrativeTag } from './ui'
import { ArtifactControls, EditableRecordList } from './versioning'
import { type LifecycleStage, NODES, NODE_CLS, PHASE_BY_KEY } from './lifecycleSkeletonData'

export function SkeletonHeader({ version, editing, onToggleHistory, onEdit }: {
  version: number; editing: boolean; onToggleHistory: () => void; onEdit: () => void
}) {
  return (
    <div className="flex items-start justify-between gap-3 mb-1 flex-wrap">
      <div>
        <h2 className="text-base font-semibold text-white">PA Case Skeleton</h2>
        <p className="text-xs text-slate-500 max-w-2xl leading-relaxed">
          The full prior-authorization lifecycle every case runs through — each stage depends on the one before it, with <span className="text-amber-300/90">gates</span> that must hold to advance and a branch at determination (approved · pended · denied → appeal). Editing is eval-gated and versioned.
        </p>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <IllustrativeTag />
        <ArtifactControls version={version} editing={editing} onToggleHistory={onToggleHistory} onEdit={onEdit} />
      </div>
    </div>
  )
}

// Minimal string-list editor for a stage's entry gates.
function EditableStringList({ items, onChange, addLabel, placeholder }: {
  items: string[]; onChange: (items: string[]) => void; addLabel: string; placeholder: string
}) {
  return (
    <div className="space-y-1.5">
      {items.map((it, i) => (
        <div key={i} className="flex items-center gap-2">
          <input
            value={it}
            onChange={e => onChange(items.map((x, j) => j === i ? e.target.value : x))}
            placeholder={placeholder}
            className="flex-1 bg-slate-900/60 border border-slate-700/50 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-slate-500"
          />
          <button onClick={() => onChange(items.filter((_, j) => j !== i))} className="w-6 h-6 rounded-md bg-slate-700/60 hover:bg-red-500/20 hover:text-red-300 text-slate-400 flex items-center justify-center shrink-0 transition-colors" title="Remove gate">×</button>
        </div>
      ))}
      <button onClick={() => onChange([...items, ''])} className="flex items-center gap-1 text-xs text-amber-400 hover:text-amber-300"><Plus className="w-3 h-3" />{addLabel}</button>
    </div>
  )
}

// Compact stage node for the read-mode diagram.
function StageCard({ s }: { s: LifecycleStage }) {
  return (
    <div className="rounded-lg border border-slate-700/60 bg-slate-800/40 p-3 flex flex-col">
      <div className="flex items-center gap-1.5 flex-wrap mb-1.5">
        <span className={`text-[10px] px-1.5 py-0.5 rounded border uppercase tracking-wide ${NODE_CLS[s.node] ?? NODE_CLS.Intake}`}>{s.node}</span>
        <p className="text-sm font-semibold text-white leading-tight">{s.name}</p>
      </div>
      {s.artifact && <span className="self-start text-[10px] px-1.5 py-0.5 rounded-full bg-violet-500/10 border border-violet-500/20 text-violet-300 font-mono mb-1.5">→ {s.artifact}</span>}
      <p className="text-[11px] text-slate-400 leading-relaxed">{s.role}</p>
      {s.gates.map((g, gi) => (
        <div key={gi} className="flex items-start gap-1.5 px-2 py-1 mt-1.5 rounded-md bg-amber-500/10 border border-amber-500/30">
          <ShieldCheck className="w-3 h-3 text-amber-400 shrink-0 mt-0.5" />
          <span className="text-[10px] text-amber-300 leading-snug"><span className="font-semibold">Gate · </span>{g}</span>
        </div>
      ))}
      {s.branch && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {s.branch.split('·').map((b, bi) => (
            <span key={bi} className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-slate-900/50 border border-slate-700/50 text-slate-400"><GitBranch className="w-2.5 h-2.5 shrink-0" />{b.trim()}</span>
          ))}
        </div>
      )}
      {s.loopsTo && (
        <div className="mt-1.5 flex items-center gap-1 text-[10px] text-violet-300"><RefreshCw className="w-3 h-3 shrink-0" />loops back to {s.loopsTo}</div>
      )}
      <div className="mt-2 pt-2 border-t border-slate-700/40 font-mono text-[10px] space-y-0.5">
        {s.fields.map(f => (
          <p key={f.name} className="break-all"><span className="text-sky-300">{f.name}</span><span className="text-slate-600">: </span><span className="text-slate-400">{f.type}</span></p>
        ))}
      </div>
    </div>
  )
}

function StageEditorCard({ s, index, total, showPhase, phase, onUpdate, onMove, onRemove }: {
  s: LifecycleStage; index: number; total: number; showPhase: string | undefined; phase: string | undefined
  onUpdate: (patch: Partial<LifecycleStage>) => void; onMove: (dir: -1 | 1) => void; onRemove: () => void
}) {
  return (
    <div>
      {showPhase && <p className="text-[10px] font-semibold text-slate-500 uppercase tracking-wide mb-1">{phase}</p>}
      <div className="rounded-xl border border-slate-700/60 bg-slate-800/40 p-4 space-y-3">
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono text-slate-500 w-5 shrink-0">{index + 1}</span>
          <input value={s.name} onChange={e => onUpdate({ name: e.target.value })} placeholder="stage name" className="flex-1 bg-slate-900/60 border border-slate-700/50 rounded-lg px-2.5 py-1.5 text-sm font-medium text-white focus:outline-none focus:border-slate-500" />
          <select value={s.node} onChange={e => onUpdate({ node: e.target.value })} className="bg-slate-900/60 border border-slate-700/50 rounded-lg px-2 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-slate-500">
            {NODES.map(n => <option key={n} value={n}>{n}</option>)}
          </select>
          <button onClick={() => onMove(-1)} disabled={index === 0} className="w-6 h-6 rounded-md bg-slate-700/60 hover:bg-slate-600 disabled:opacity-30 text-slate-300 flex items-center justify-center shrink-0" title="Move up"><ArrowUp className="w-3.5 h-3.5" /></button>
          <button onClick={() => onMove(1)} disabled={index === total - 1} className="w-6 h-6 rounded-md bg-slate-700/60 hover:bg-slate-600 disabled:opacity-30 text-slate-300 flex items-center justify-center shrink-0" title="Move down"><ArrowDown className="w-3.5 h-3.5" /></button>
          <button onClick={onRemove} className="w-6 h-6 rounded-md bg-slate-700/60 hover:bg-red-500/20 hover:text-red-300 text-slate-400 flex items-center justify-center shrink-0" title="Delete stage">×</button>
        </div>
        <textarea value={s.role} onChange={e => onUpdate({ role: e.target.value })} rows={2} placeholder="what this stage does" className="w-full bg-slate-900/60 border border-slate-700/50 rounded-lg px-2.5 py-2 text-xs text-slate-200 focus:outline-none focus:border-slate-500 resize-none" />
        <div className="space-y-1">
          <label className="text-[10px] font-semibold text-slate-500 uppercase tracking-wide">Entry gates · all must hold to advance</label>
          <EditableStringList items={s.gates} onChange={gates => onUpdate({ gates })} addLabel="Add gate" placeholder="a condition that must be true to proceed" />
        </div>
        <div className="space-y-1">
          <label className="text-[10px] font-semibold text-slate-500 uppercase tracking-wide">Schema fields</label>
          <EditableRecordList
            items={s.fields}
            onChange={fields => onUpdate({ fields })}
            addLabel="Add field"
            blank={{ name: '', type: '' }}
            fields={[{ key: 'name', placeholder: 'field', grow: 2 }, { key: 'type', placeholder: 'type', grow: 3 }]}
          />
        </div>
        <div className="space-y-1">
          <label className="text-[10px] font-semibold text-slate-500 uppercase tracking-wide">Artifact produced (optional)</label>
          <input value={s.artifact ?? ''} onChange={e => onUpdate({ artifact: e.target.value })} placeholder="e.g. prior_auth | appeal | determination" className="w-full bg-slate-900/60 border border-slate-700/50 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200 focus:outline-none focus:border-slate-500" />
        </div>
      </div>
    </div>
  )
}

export function LifecycleStageEditor({ stages, onUpdate, onMove, onRemove, onAdd }: {
  stages: LifecycleStage[]
  onUpdate: (i: number, patch: Partial<LifecycleStage>) => void
  onMove: (i: number, dir: -1 | 1) => void
  onRemove: (i: number) => void
  onAdd: () => void
}) {
  return (
    <div className="space-y-3 mt-3">
      {stages.map((s, i) => {
        const phase = PHASE_BY_KEY[s.key]
        const showPhase = phase && phase !== (i > 0 ? PHASE_BY_KEY[stages[i - 1].key] : undefined) ? phase : undefined
        return (
          <StageEditorCard
            key={s.key} s={s} index={i} total={stages.length} showPhase={showPhase} phase={phase}
            onUpdate={patch => onUpdate(i, patch)} onMove={dir => onMove(i, dir)} onRemove={() => onRemove(i)}
          />
        )
      })}
      <button onClick={onAdd} className="flex items-center gap-1.5 text-xs text-emerald-400 hover:text-emerald-300"><Plus className="w-3.5 h-3.5" />Add stage</button>
    </div>
  )
}

export function LifecycleFlowchart({ phases }: { phases: { label: string; stages: LifecycleStage[] }[] }) {
  return (
    <div className="mt-3 flex flex-col lg:flex-row lg:items-stretch gap-3 lg:gap-2">
      {phases.map((ph, pi) => (
        <div key={ph.label} className="contents">
          {/* Phase = a bounded group with a numbered header */}
          <div className="flex-1 min-w-0 flex flex-col rounded-xl border border-slate-700/50 bg-slate-900/40 p-3">
            <div className="flex items-center gap-2 mb-3">
              <span className="w-6 h-6 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-xs font-bold flex items-center justify-center shrink-0">{pi + 1}</span>
              <div className="min-w-0">
                <p className="text-[10px] font-mono text-slate-600 uppercase tracking-wider leading-none mb-0.5">Phase</p>
                <p className="text-sm font-semibold text-white leading-tight truncate">{ph.label}</p>
              </div>
            </div>
            <div className="flex flex-col flex-1">
              {ph.stages.map((s, si) => (
                <div key={s.key}>
                  <StageCard s={s} />
                  {si < ph.stages.length - 1 && (
                    <div className="flex justify-center py-1 text-slate-500"><ArrowDown className="w-4 h-4" /></div>
                  )}
                </div>
              ))}
            </div>
          </div>
          {pi < phases.length - 1 && (
            <div className="flex lg:flex-col items-center justify-center shrink-0 py-1 lg:py-0 lg:px-0.5 text-emerald-500/70">
              <ArrowRight className="w-6 h-6 rotate-90 lg:rotate-0" />
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
