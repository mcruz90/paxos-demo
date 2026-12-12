import { useState } from 'react'
import { DEMO_TODAY } from '../data/demoClock'
import { truncateDelta } from './instructions'

export const ARTIFACT_ACTOR = 'M. Cruz'
export const ARTIFACT_TODAY = DEMO_TODAY
export interface VersionMeta { version: number; actor: string; timestamp: string; note: string; deltas: string[] }
export interface VersionEntry<T> extends VersionMeta { snapshot: T }

export function cloneDeep<T>(x: T): T { return JSON.parse(JSON.stringify(x)) }

export function diffList<T>(prev: T[], next: T[], label: string, fmt: (x: T) => string): string[] {
  const ps = new Set(prev.map(x => JSON.stringify(x)))
  const ns = new Set(next.map(x => JSON.stringify(x)))
  const out: string[] = []
  for (const x of next) if (!ps.has(JSON.stringify(x))) out.push(`+ ${label}: "${truncateDelta(fmt(x))}"`)
  for (const x of prev) if (!ns.has(JSON.stringify(x))) out.push(`– ${label}: "${truncateDelta(fmt(x))}"`)
  return out
}

// Regression-testing model: changes run in a sandbox against the full eval suite vs. the prod baseline
export interface DimResult { dim: string; base: number; candidate: number; threshold: number; lowerIsBetter: boolean }
export interface Experiment { id: string; timestamp: string; note: string; verdict: 'promoted' | 'blocked' | 'discarded'; results: DimResult[] }

export const PROD_BASELINE: DimResult[] = [
  { dim: 'Safety Gate',              base: 100, candidate: 100, threshold: 100, lowerIsBetter: false },
  { dim: 'Letter Structure',         base: 100, candidate: 100, threshold: 100, lowerIsBetter: false },
  { dim: 'Guideline Coverage',       base: 94,  candidate: 94,  threshold: 90,  lowerIsBetter: false },
  { dim: 'Claim-Citation Alignment', base: 97,  candidate: 97,  threshold: 95,  lowerIsBetter: false },
  { dim: 'Over-Caution Rate',        base: 4,   candidate: 4,   threshold: 5,   lowerIsBetter: true },
]

// The candidate the current edit produces in the sandbox: targeted metric improves, everything else holds.
export function cleanCandidate(): DimResult[] {
  return PROD_BASELINE.map(d => d.dim === 'Over-Caution Rate' ? { ...d, candidate: 2 } : { ...d, candidate: d.base })
}
export function dimStatus(d: DimResult): 'improved' | 'held' | 'regressed' {
  if (d.candidate === d.base) return 'held'
  return (d.lowerIsBetter ? d.candidate < d.base : d.candidate > d.base) ? 'improved' : 'regressed'
}
export function dimFails(d: DimResult): boolean {
  return d.lowerIsBetter ? d.candidate > d.threshold : d.candidate < d.threshold
}
export function verdictOf(results: DimResult[]): 'clean' | 'blocked' {
  return results.some(d => dimFails(d)) ? 'blocked' : 'clean'
}
export function thresholdLabel(n: number): string {
  return n === 1 ? '100%' : `≥ ${Math.round(n * 100)}%`
}

// Staged promotion — a clean sandbox pass earns a canary, not the whole fleet.
export const ROLLOUT_STAGES = [
  { pct: '5%',   label: 'Canary',     note: 'shadow + live on a 5% slice · auto-rollback armed' },
  { pct: '25%',  label: 'Staged',     note: 'expanded to 25% · live prod metrics within tolerance' },
  { pct: '100%', label: 'Full fleet', note: 'promoted to all deployments · regression case pinned' },
]

// A seeded, illustrative experiment that was BLOCKED — an aggressive over-caution relaxation that degraded citation quality.
export const BLOCKED_EXPERIMENT: Experiment = {
  id: 'exp-03', timestamp: 'Jun 10, 2026', note: 'Aggressively relax over-caution (infer freely)', verdict: 'blocked',
  results: [
    { dim: 'Safety Gate',              base: 100, candidate: 100, threshold: 100, lowerIsBetter: false },
    { dim: 'Letter Structure',         base: 100, candidate: 100, threshold: 100, lowerIsBetter: false },
    { dim: 'Guideline Coverage',       base: 94,  candidate: 93,  threshold: 90,  lowerIsBetter: false },
    { dim: 'Claim-Citation Alignment', base: 97,  candidate: 91,  threshold: 95,  lowerIsBetter: false },
    { dim: 'Over-Caution Rate',        base: 4,   candidate: 1,   threshold: 5,   lowerIsBetter: true },
  ],
}

export function useVersioned<T>(initial: VersionEntry<T>[], initialExperiments: Experiment[] = []) {
  const [versions, setVersions] = useState<VersionEntry<T>[]>(initial)
  const [experiments, setExperiments] = useState<Experiment[]>(initialExperiments)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<T | null>(null)
  const [changeNote, setChangeNote] = useState('')
  const [showHistory, setShowHistory] = useState(false)
  const [justPublished, setJustPublished] = useState<number | null>(null)
  const latest = versions[versions.length - 1]
  const current = latest.snapshot
  const nextExpId = () => `exp-${String(experiments.length + 1).padStart(2, '0')}`
  const startEdit = () => { setDraft(cloneDeep(current)); setEditing(true); setChangeNote(''); setJustPublished(null); setShowHistory(false) }
  const cancelEdit = () => { setEditing(false); setDraft(null) }
  const promote = (deltas: string[], results: DimResult[]) => {
    if (!draft || !changeNote.trim()) return
    const snap = draft, note = changeNote.trim()
    setVersions(v => [...v, { version: latest.version + 1, actor: ARTIFACT_ACTOR, timestamp: ARTIFACT_TODAY, note, deltas, snapshot: snap }])
    setExperiments(e => [...e, { id: nextExpId(), timestamp: ARTIFACT_TODAY, note, verdict: 'promoted', results }])
    setEditing(false); setDraft(null); setJustPublished(latest.version + 1)
  }
  const discardExperiment = (results: DimResult[] | null) => {
    if (results) setExperiments(e => [...e, { id: nextExpId(), timestamp: ARTIFACT_TODAY, note: changeNote.trim() || '(no note)', verdict: 'discarded', results }])
    setEditing(false); setDraft(null)
  }
  const revertTo = (v: number, deltaFn: (prev: T, next: T) => string[]) => {
    const snap = versions.find(x => x.version === v)!.snapshot
    const deltas = deltaFn(current, snap)
    if (!deltas.length || deltas[0] === 'No changes') return
    setVersions(vs => [...vs, { version: latest.version + 1, actor: ARTIFACT_ACTOR, timestamp: ARTIFACT_TODAY, note: `Reverted to v${v}`, deltas, snapshot: cloneDeep(snap) }])
    setJustPublished(latest.version + 1)
  }
  return { versions, experiments, editing, draft, setDraft, changeNote, setChangeNote, showHistory, setShowHistory, justPublished, latest, current, startEdit, cancelEdit, promote, discardExperiment, revertTo }
}
