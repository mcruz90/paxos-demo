import { describe, it, expect } from 'vitest'
import { ARTIFACT_TODAY, diffList, dimStatus, dimFails, verdictOf, type DimResult } from './versioning'
import { thresholdLabel } from '../data/evalRubric'

describe('diffList', () => {
  const fmt = (x: { k: string }) => x.k
  it('reports additions with a + prefix', () => {
    const out = diffList([{ k: 'a' }], [{ k: 'a' }, { k: 'b' }], 'rule', fmt)
    expect(out).toEqual(['+ rule: "b"'])
  })
  it('reports removals (not as additions)', () => {
    const out = diffList([{ k: 'a' }, { k: 'b' }], [{ k: 'a' }], 'rule', fmt)
    expect(out).toHaveLength(1)
    expect(out[0]).toContain('rule: "b"')
    expect(out[0]).not.toContain('+')
  })
  it('returns nothing when the lists match', () => {
    expect(diffList([{ k: 'a' }], [{ k: 'a' }], 'rule', fmt)).toEqual([])
  })
})

describe('thresholdLabel', () => {
  it('shows 100% for a hard gate and ≥ N% otherwise', () => {
    expect(thresholdLabel(1)).toBe('100%')
    expect(thresholdLabel(0.85)).toBe('≥ 85%')
  })
})

const dim = (over: Partial<DimResult>): DimResult =>
  ({ dim: 'X', base: 90, candidate: 90, threshold: 90, lowerIsBetter: false, ...over })

describe('dimStatus / dimFails / verdictOf', () => {
  it('classifies improved / held / regressed by direction', () => {
    expect(dimStatus(dim({ candidate: 94 }))).toBe('improved')
    expect(dimStatus(dim({ candidate: 90 }))).toBe('held')
    expect(dimStatus(dim({ candidate: 85 }))).toBe('regressed')
    // lowerIsBetter flips the direction
    expect(dimStatus(dim({ base: 4, candidate: 2, threshold: 5, lowerIsBetter: true }))).toBe('improved')
  })
  it('fails a dimension that crosses its threshold', () => {
    expect(dimFails(dim({ candidate: 80, threshold: 90 }))).toBe(true)
    expect(dimFails(dim({ candidate: 95, threshold: 90 }))).toBe(false)
    expect(dimFails(dim({ base: 4, candidate: 7, threshold: 5, lowerIsBetter: true }))).toBe(true)
  })
  it('blocks the verdict if any dimension fails, else clean', () => {
    expect(verdictOf([dim({}), dim({ candidate: 95 })])).toBe('clean')
    expect(verdictOf([dim({}), dim({ candidate: 80, threshold: 90 })])).toBe('blocked')
  })
})

const MONTHS: Record<string, number> = {
  Jan: 0, Feb: 1, Mar: 2, Apr: 3, May: 4, Jun: 5,
  Jul: 6, Aug: 7, Sep: 8, Oct: 9, Nov: 10, Dec: 11,
}

function parseMonDayYear(raw: string): Date {
  const m = raw.match(/^([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})$/)
  if (!m || MONTHS[m[1]] === undefined) throw new Error(`Invalid date format: ${raw}`)
  const dt = new Date(Date.UTC(Number(m[3]), MONTHS[m[1]], Number(m[2])))
  if (dt.getUTCFullYear() !== Number(m[3]) || dt.getUTCMonth() !== MONTHS[m[1]] || dt.getUTCDate() !== Number(m[2])) {
    throw new Error(`Invalid calendar date: ${raw}`)
  }
  return dt
}

describe('ARTIFACT_TODAY', () => {
  it('anchors user version stamps to the PR #39 Dec 2026 present anchor (never Jun 2026)', () => {
    expect(ARTIFACT_TODAY).not.toContain('Jun')
    expect(ARTIFACT_TODAY).toMatch(/^Dec \d{1,2}, 2026$/)
    const parsed = parseMonDayYear(ARTIFACT_TODAY)
    expect(parsed.getTime()).toBeGreaterThanOrEqual(Date.UTC(2026, 11, 4))
    expect(parsed.getTime()).toBeLessThanOrEqual(Date.UTC(2026, 11, 31))
  })
})
