import { Plus, Clock, CheckCircle, Pencil } from 'lucide-react'

export {
  ARTIFACT_ACTOR, ARTIFACT_TODAY, BLOCKED_EXPERIMENT, cleanCandidate, cloneDeep, diffList,
  type DimResult, dimFails, dimStatus, type Experiment, PROD_BASELINE, ROLLOUT_STAGES,
  thresholdLabel, useVersioned, verdictOf, type VersionEntry, type VersionMeta,
} from './versioningModel'
export { RegressionTable, SandboxPromotionBar } from './SandboxPromotionBar'
export { VersionHistoryPanel } from './VersionHistoryPanel'

export function ArtifactControls({ version, editing, onToggleHistory, onEdit, editable = true }: { version: number; editing: boolean; onToggleHistory: () => void; onEdit: () => void; editable?: boolean }) {
  return (
    <div className="flex items-center gap-2 shrink-0">
      <span className="text-xs font-mono px-2 py-1 rounded-md bg-emerald-500/10 text-emerald-300 border border-emerald-500/20" title="Live production version">prod v{version}</span>
      <button onClick={onToggleHistory} className="flex items-center gap-1 text-xs px-2 py-1 rounded-md bg-slate-700/60 hover:bg-slate-700 text-slate-300 transition-colors"><Clock className="w-3 h-3" />History</button>
      {editable && !editing && <button onClick={onEdit} className="flex items-center gap-1 text-xs px-2.5 py-1 rounded-md bg-slate-700 hover:bg-slate-600 text-white transition-colors"><Pencil className="w-3 h-3" />Edit</button>}
    </div>
  )
}

export function JustPublishedBanner({ version, scope }: { version: number; scope: string }) {
  return (
    <div className="flex items-center gap-3 px-4 py-2.5 bg-emerald-950/40 border border-emerald-500/30 rounded-lg">
      <CheckCircle className="w-4 h-4 text-emerald-400 shrink-0" />
      <span className="text-xs text-emerald-300">Promoted to production as <span className="font-mono">v{version}</span> · cleared the full-suite regression check in sandbox. {scope}</span>
    </div>
  )
}

export function EditableRecordList<T extends Record<string, string>>({ items, fields, onChange, addLabel, blank }: {
  items: T[]
  fields: { key: keyof T & string; placeholder: string; options?: string[]; grow?: number }[]
  onChange: (items: T[]) => void
  addLabel: string
  blank: T
}) {
  const update = (i: number, key: string, val: string) => onChange(items.map((it, j) => j === i ? { ...it, [key]: val } : it))
  const remove = (i: number) => onChange(items.filter((_, j) => j !== i))
  const add = () => onChange([...items, { ...blank }])
  const cols = fields.map(f => `${f.grow ?? 1}fr`).join(' ')
  return (
    <div className="space-y-2">
      {items.map((it, i) => (
        <div key={i} className="flex items-start gap-2">
          <div className="flex-1 grid gap-2" style={{ gridTemplateColumns: cols }}>
            {fields.map(f => f.options ? (
              <select key={f.key} value={it[f.key]} onChange={e => update(i, f.key, e.target.value)} className="bg-slate-900/60 border border-slate-700/50 rounded-lg px-2 py-2 text-xs text-slate-200 focus:outline-none focus:border-slate-500">
                {f.options.map(o => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : (
              <input key={f.key} value={it[f.key]} onChange={e => update(i, f.key, e.target.value)} placeholder={f.placeholder} className="bg-slate-900/60 border border-slate-700/50 rounded-lg px-2.5 py-2 text-xs text-slate-200 focus:outline-none focus:border-slate-500" />
            ))}
          </div>
          <button onClick={() => remove(i)} className="w-7 h-7 rounded-lg bg-slate-700/60 hover:bg-red-500/20 hover:text-red-300 text-slate-400 flex items-center justify-center shrink-0 transition-colors" title="Delete">×</button>
        </div>
      ))}
      <button onClick={add} className="flex items-center gap-1 text-xs text-emerald-400 hover:text-emerald-300"><Plus className="w-3 h-3" />{addLabel}</button>
    </div>
  )
}
