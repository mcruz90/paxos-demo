import { useState } from 'react'
import { CheckCircle, Loader2, Zap, AlertTriangle, Shield, Info, Pencil, Rocket, Beaker } from 'lucide-react'
import { cleanCandidate, type DimResult, dimFails, dimStatus, PROD_BASELINE, ROLLOUT_STAGES, verdictOf } from './versioningModel'

export function RegressionTable({ results }: { results: DimResult[] }) {
  return (
    <div className="bg-slate-900/50 border border-slate-700/50 rounded-lg overflow-hidden">
      <table className="w-full text-xs">
        <thead>
          <tr className="border-b border-slate-700/50 text-slate-500 uppercase tracking-wide">
            <th className="text-left px-3 py-2 font-medium">Dimension</th>
            <th className="text-center px-3 py-2 font-medium">Prod</th>
            <th className="text-center px-3 py-2 font-medium">Sandbox</th>
            <th className="text-center px-3 py-2 font-medium">Δ</th>
            <th className="text-right px-3 py-2 font-medium">Result</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {results.map(d => {
            const status = dimStatus(d)
            const fails = dimFails(d)
            const delta = d.candidate - d.base
            const deltaStr = delta === 0 ? '—' : (delta > 0 ? `+${delta}` : `${delta}`)
            const label = fails ? '⚠ regressed · below threshold' : status === 'improved' ? '▲ improved' : status === 'regressed' ? '▼ within tolerance' : 'held'
            const cls = fails ? 'text-red-300' : status === 'improved' ? 'text-emerald-300' : status === 'regressed' ? 'text-amber-300' : 'text-slate-500'
            return (
              <tr key={d.dim}>
                <td className="px-3 py-2 text-slate-300">{d.dim}</td>
                <td className="px-3 py-2 text-center font-mono text-slate-400">{d.base}%</td>
                <td className={`px-3 py-2 text-center font-mono ${fails ? 'text-red-300' : 'text-slate-200'}`}>{d.candidate}%</td>
                <td className="px-3 py-2 text-center font-mono text-slate-500">{deltaStr}</td>
                <td className={`px-3 py-2 text-right whitespace-nowrap ${cls}`}>{label}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function PendingChangesSummary({ deltas, hasChanges, aiProposed }: { deltas: string[]; hasChanges: boolean; aiProposed?: boolean }) {
  return (
    <div>
      <div className="flex items-center gap-2 mb-2">
        <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Pending changes</p>
        {hasChanges && (aiProposed
          ? <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded-full bg-violet-500/15 text-violet-300 border border-violet-500/30"><Zap className="w-3 h-3" />AI-generated</span>
          : <span className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded-full bg-slate-700/40 text-slate-400 border border-slate-600/30"><Pencil className="w-3 h-3" />Manual edit</span>)}
      </div>
      {hasChanges ? (
        <div className="font-mono text-xs space-y-1">
          {deltas.map((d, i) => <p key={i} className={d.startsWith('+') ? 'text-emerald-300' : d.startsWith('–') ? 'text-red-300' : 'text-sky-300'}>{d}</p>)}
        </div>
      ) : <p className="text-xs text-slate-500">No changes yet — edit the fields above.</p>}
    </div>
  )
}

function DraftStageControls({ hasChanges, changeNote, setChangeNote, onCancel, onDeploy }: {
  hasChanges: boolean; changeNote: string; setChangeNote: (s: string) => void; onCancel: () => void; onDeploy: () => void
}) {
  return (
    <>
      <div className="flex items-start gap-2 px-3 py-2 bg-slate-900/50 border border-slate-700/50 rounded-lg">
        <Shield className="w-3.5 h-3.5 text-slate-500 shrink-0 mt-0.5" />
        <p className="text-xs text-slate-500">Changes deploy to an isolated <span className="text-slate-400">sandbox</span> first — never straight to production. The full eval suite runs there before anything can be promoted.</p>
      </div>
      <input value={changeNote} onChange={e => setChangeNote(e.target.value)} placeholder="Change note (required) — e.g. why this edit is safe" className="w-full bg-slate-900/60 border border-slate-700/50 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-slate-500" />
      <div className="flex gap-3">
        <button onClick={onCancel} className="px-4 py-2 bg-slate-700 hover:bg-slate-600 text-slate-300 rounded-lg text-sm font-medium transition-colors">Cancel</button>
        <button onClick={onDeploy} disabled={!hasChanges || !changeNote.trim()} className="flex items-center gap-2 px-4 py-2 bg-violet-600 hover:bg-violet-500 disabled:opacity-40 disabled:cursor-not-allowed text-white rounded-lg text-sm font-medium transition-colors ml-auto"><Beaker className="w-4 h-4" />Deploy to sandbox</button>
      </div>
    </>
  )
}

function EvaluatingStageView() {
  return (
    <div className="space-y-2">
      <p className="text-xs text-slate-400 flex items-center gap-2"><Loader2 className="w-3.5 h-3.5 animate-spin" />Running the full eval suite in the sandbox — every dimension, not just the one you changed…</p>
      {PROD_BASELINE.map(d => (
        <div key={d.dim} className="flex items-center gap-2.5 text-xs">
          <Loader2 className="w-3 h-3 animate-spin text-slate-500 shrink-0" />
          <span className="text-slate-400 flex-1">{d.dim}</span>
        </div>
      ))}
    </div>
  )
}

function ReportStageView({ candidate, verdict, clusterCases, onDiscard, onKeepIterating, onPromote }: {
  candidate: DimResult[]; verdict: 'clean' | 'blocked'; clusterCases?: number
  onDiscard: () => void; onKeepIterating: () => void; onPromote: () => void
}) {
  return (
    <div className="space-y-3">
      <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Sandbox experiment · candidate vs production baseline</p>
      {clusterCases !== undefined && (
        <div className="flex items-center gap-2 px-3 py-2 bg-slate-900/50 border border-slate-700/50 rounded-lg">
          <CheckCircle className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
          <span className="text-xs text-slate-300">Cluster reproduction · <span className="font-mono text-emerald-300">{clusterCases}/{clusterCases}</span> failing cases now pass under the candidate.</span>
        </div>
      )}
      <RegressionTable results={candidate} />
      <p className="text-xs text-slate-500 flex items-start gap-1.5"><Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />{clusterCases !== undefined ? `Validated against all ${clusterCases} cluster cases AND the full regression suite — the fix resolves the cluster without degrading anything else (e.g. citation quality).` : `Regression check ran across all ${candidate.length} dimensions — confirming the targeted fix didn’t degrade anything else (e.g. citation quality).`}</p>
      {verdict === 'clean' ? (
        <div className="flex items-start gap-2 px-3 py-2 bg-emerald-950/40 border border-emerald-500/30 rounded-lg">
          <CheckCircle className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" /><span className="text-xs text-emerald-300">No regressions detected — ready for a <span className="font-medium">staged rollout</span> (canary → 25% → fleet), not an instant fleet-wide flip. Live prod metrics are watched at each stage with auto-rollback armed.</span>
        </div>
      ) : (
        <div className="flex items-center gap-2 px-3 py-2 bg-red-950/40 border border-red-500/30 rounded-lg">
          <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" /><span className="text-xs text-red-300">Regression detected — promotion blocked. Keep iterating or discard.</span>
        </div>
      )}
      <div className="flex gap-3">
        <button onClick={onDiscard} className="px-4 py-2 bg-slate-700 hover:bg-slate-600 text-slate-300 rounded-lg text-sm font-medium transition-colors">Discard experiment</button>
        <button onClick={onKeepIterating} className="px-4 py-2 bg-slate-700 hover:bg-slate-600 text-slate-300 rounded-lg text-sm font-medium transition-colors">Keep iterating</button>
        <button onClick={onPromote} disabled={verdict !== 'clean'} className="flex items-center gap-2 px-4 py-2 bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 disabled:cursor-not-allowed text-white rounded-lg text-sm font-medium transition-colors ml-auto"><Rocket className="w-4 h-4" />Promote · staged rollout</button>
      </div>
    </div>
  )
}

function RolloutStageView({ rolloutStep }: { rolloutStep: number }) {
  return (
    <div className="space-y-3">
      <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Staged rollout · canary → fleet</p>
      <div className="space-y-2">
        {ROLLOUT_STAGES.map((s, i) => {
          const done = i < rolloutStep
          const active = i === rolloutStep
          return (
            <div key={s.pct} className={`flex items-center gap-3 px-3 py-2.5 rounded-lg border ${active ? 'border-emerald-500/40 bg-emerald-950/30' : done ? 'border-slate-700/50 bg-slate-900/40' : 'border-slate-800 bg-slate-900/20 opacity-50'}`}>
              {done ? <CheckCircle className="w-4 h-4 text-emerald-400 shrink-0" /> : active ? <Loader2 className="w-4 h-4 text-emerald-400 animate-spin shrink-0" /> : <span className="w-4 h-4 rounded-full border border-slate-600 shrink-0" />}
              <span className="text-xs font-mono text-slate-200 w-12">{s.pct}</span>
              <span className="text-xs font-medium text-slate-300 w-20">{s.label}</span>
              <span className="text-xs text-slate-500 flex-1">{s.note}</span>
            </div>
          )
        })}
      </div>
      <p className="text-xs text-slate-500 flex items-start gap-1.5"><Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />Each stage watches live production metrics against the sandbox baseline. A regression beyond tolerance auto-rolls-back to the previous version — no fleet-wide promotion from a single offline pass.</p>
    </div>
  )
}

export function SandboxPromotionBar({ deltas, changeNote, setChangeNote, onPromote, onDiscard, clusterCases, aiProposed }: {
  deltas: string[]; changeNote: string; setChangeNote: (s: string) => void
  onPromote: (results: DimResult[]) => void
  onDiscard: (results: DimResult[] | null) => void
  clusterCases?: number
  aiProposed?: boolean
}) {
  const [stage, setStage] = useState<'draft' | 'evaluating' | 'report' | 'rollout'>('draft')
  const [rolloutStep, setRolloutStep] = useState(0)
  const hasChanges = deltas.length > 0 && deltas[0] !== 'No changes'
  const candidate = cleanCandidate()
  const verdict = verdictOf(candidate)
  const deploy = () => { setStage('evaluating'); setTimeout(() => setStage('report'), 1700) }
  // A clean sandbox pass does NOT promote fleet-wide — it begins a staged canary
  // rollout with live prod-metric monitoring and auto-rollback, then completes.
  const beginRollout = () => {
    setStage('rollout'); setRolloutStep(0)
    setTimeout(() => setRolloutStep(1), 1000)
    setTimeout(() => setRolloutStep(2), 2000)
    setTimeout(() => onPromote(candidate), 3100)
  }

  return (
    <div className="bg-slate-800/40 border border-violet-500/30 rounded-xl p-5 space-y-4">
      <PendingChangesSummary deltas={deltas} hasChanges={hasChanges} aiProposed={aiProposed} />
      {stage === 'draft' && (
        <DraftStageControls hasChanges={hasChanges} changeNote={changeNote} setChangeNote={setChangeNote} onCancel={() => onDiscard(null)} onDeploy={deploy} />
      )}
      {stage === 'evaluating' && <EvaluatingStageView />}
      {stage === 'report' && (
        <ReportStageView candidate={candidate} verdict={verdict} clusterCases={clusterCases} onDiscard={() => onDiscard(candidate)} onKeepIterating={() => setStage('draft')} onPromote={beginRollout} />
      )}
      {stage === 'rollout' && <RolloutStageView rolloutStep={rolloutStep} />}
    </div>
  )
}
