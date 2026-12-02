import { describe, expect, it, vi } from 'vitest'
import {
  evaluatePolicyCoverageAge,
  formatPolicyCoverageSourceLine,
} from './policyCoverageAge'

const BASE_COVERAGE = {
  state: 'defined' as const,
  source_snapshot: {
    accepted_run: 'source-watch-20261001T141437Z',
    snapshot_date: '2026-10-01',
  },
  age_limits_days: {
    may_be_out_of_date: 45,
    out_of_date: 90,
  },
}

describe('policyCoverageAge (clearauth-eval decision 0053)', () => {
  it('treats exactly 45 days as fresh with no warning and current counts allowed', () => {
    const res = evaluatePolicyCoverageAge(BASE_COVERAGE, '2026-11-15')
    expect(res).toEqual({
      status: 'fresh',
      ageDays: 45,
      banner: null,
      showCountsAsCurrent: true,
    })
  })

  it('warns on day 46 with exact May be out of date message and keeps counts visible', () => {
    const res = evaluatePolicyCoverageAge(BASE_COVERAGE, '2026-11-16')
    expect(res).toEqual({
      status: 'may_be_out_of_date',
      ageDays: 46,
      banner: 'May be out of date: source snapshot is 46 days old',
      showCountsAsCurrent: true,
    })
  })

  it('warns on exactly 90 days with May be out of date message and keeps counts visible', () => {
    const res = evaluatePolicyCoverageAge(BASE_COVERAGE, '2026-12-30')
    expect(res).toEqual({
      status: 'may_be_out_of_date',
      ageDays: 90,
      banner: 'May be out of date: source snapshot is 90 days old',
      showCountsAsCurrent: true,
    })
  })

  it('marks 91 days as Out of date and hides counts as current', () => {
    const res = evaluatePolicyCoverageAge(BASE_COVERAGE, '2026-12-31')
    expect(res.status).toBe('out_of_date')
    expect(res.ageDays).toBe(91)
    expect(res.banner).toContain('Out of date')
    expect(res.showCountsAsCurrent).toBe(false)
  })

  it('reads thresholds from age_limits_days rather than hardcoding 45 and 90', () => {
    const customLimits = {
      ...BASE_COVERAGE,
      age_limits_days: { may_be_out_of_date: 10, out_of_date: 20 },
    }
    expect(evaluatePolicyCoverageAge(customLimits, '2026-10-11')).toMatchObject({
      status: 'fresh',
      ageDays: 10,
      banner: null,
      showCountsAsCurrent: true,
    })
    expect(evaluatePolicyCoverageAge(customLimits, '2026-10-12')).toMatchObject({
      status: 'may_be_out_of_date',
      ageDays: 11,
      banner: 'May be out of date: source snapshot is 11 days old',
      showCountsAsCurrent: true,
    })
    expect(evaluatePolicyCoverageAge(customLimits, '2026-10-21')).toMatchObject({
      status: 'may_be_out_of_date',
      ageDays: 20,
      banner: 'May be out of date: source snapshot is 20 days old',
      showCountsAsCurrent: true,
    })
    expect(evaluatePolicyCoverageAge(customLimits, '2026-10-22')).toMatchObject({
      status: 'out_of_date',
      ageDays: 21,
      showCountsAsCurrent: false,
    })
  })

  it('computes age from policy_coverage.source_snapshot.snapshot_date and ignores generated_at', () => {
    const coverageWithGeneratedAt = {
      ...BASE_COVERAGE,
      generated_at: '2026-11-16T12:00:00Z',
    }
    const res = evaluatePolicyCoverageAge(coverageWithGeneratedAt, '2026-11-16')
    expect(res.ageDays).toBe(46)
    expect(res.status).toBe('may_be_out_of_date')
  })

  it('returns not_defined when policy_coverage.state is not defined', () => {
    const notBuilt = {
      ...BASE_COVERAGE,
      state: 'not_built' as const,
      source_snapshot: { accepted_run: null, snapshot_date: null },
    }
    expect(evaluatePolicyCoverageAge(notBuilt, '2026-11-16')).toEqual({
      status: 'not_defined',
      ageDays: null,
      banner: null,
      showCountsAsCurrent: false,
    })
    expect(evaluatePolicyCoverageAge(null, '2026-11-16')).toEqual({
      status: 'not_defined',
      ageDays: null,
      banner: null,
      showCountsAsCurrent: false,
    })
  })

  it('does not treat a future snapshot_date as fresh or 0 days old and hides counts as current', () => {
    const res = evaluatePolicyCoverageAge(BASE_COVERAGE, '2026-09-30')
    expect(res.status).not.toBe('fresh')
    expect(res.status).toBe('future_date')
    expect(res.ageDays).toBe(-1)
    expect(res.showCountsAsCurrent).toBe(false)
    expect(res.banner).toMatch(/future/i)
  })

  it('uses local calendar day for Date objects so Toronto evenings after 19:00 do not jump ahead a day', () => {
    const lateEvening = new Date(2026, 10, 15, 21, 0, 0)
    expect(evaluatePolicyCoverageAge(BASE_COVERAGE, lateEvening)).toEqual({
      status: 'fresh',
      ageDays: 45,
      banner: null,
      showCountsAsCurrent: true,
    })

    const torontoEveningUtcNextDay = new Date('2026-11-16T01:00:00Z')
    vi.spyOn(torontoEveningUtcNextDay, 'getFullYear').mockReturnValue(2026)
    vi.spyOn(torontoEveningUtcNextDay, 'getMonth').mockReturnValue(10)
    vi.spyOn(torontoEveningUtcNextDay, 'getDate').mockReturnValue(15)
    expect(evaluatePolicyCoverageAge(BASE_COVERAGE, torontoEveningUtcNextDay)).toEqual({
      status: 'fresh',
      ageDays: 45,
      banner: null,
      showCountsAsCurrent: true,
    })
  })

  it('formats the decision 0053 source document coverage wording', () => {
    expect(formatPolicyCoverageSourceLine('2026-10-01')).toBe(
      'Source document on file, accepted 2026-10-01. Criteria not compared with the document.',
    )
    expect(formatPolicyCoverageSourceLine(null)).toBeNull()
  })
})
