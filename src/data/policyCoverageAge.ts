import type { EvalSnapshot } from '../generated/evalSnapshotTypes'

export type PolicyCoverageAgeStatus =
  | 'fresh'
  | 'may_be_out_of_date'
  | 'out_of_date'
  | 'future_date'
  | 'not_defined'

export interface PolicyCoverageAgeResult {
  status: PolicyCoverageAgeStatus
  ageDays: number | null
  banner: string | null
  showCountsAsCurrent: boolean
}

export type PolicyCoverageAgeInput = Pick<
  EvalSnapshot['policy_coverage'],
  'state' | 'source_snapshot' | 'age_limits_days'
>

const MS_PER_DAY = 86_400_000
const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/

function parseCalendarDayMs(input: string | Date): number | null {
  if (input instanceof Date) {
    if (Number.isNaN(input.getTime())) return null
    return Date.UTC(input.getFullYear(), input.getMonth(), input.getDate())
  }
  const trimmed = input.trim()
  const match = ISO_DATE_RE.exec(trimmed)
  if (match) {
    const year = Number(match[1])
    const month = Number(match[2])
    const day = Number(match[3])
    const ms = Date.UTC(year, month - 1, day)
    const check = new Date(ms)
    if (check.getUTCFullYear() !== year || check.getUTCMonth() !== month - 1 || check.getUTCDate() !== day) {
      return null
    }
    return ms
  }
  const parsed = new Date(trimmed)
  if (Number.isNaN(parsed.getTime())) return null
  return Date.UTC(parsed.getFullYear(), parsed.getMonth(), parsed.getDate())
}

export function formatPolicyCoverageSourceLine(snapshotDate: string | null | undefined): string | null {
  if (!snapshotDate) return null
  const clean = snapshotDate.trim()
  if (!clean) return null
  return `Source document on file, accepted ${clean}. Criteria not compared with the document.`
}

export function evaluatePolicyCoverageAge(
  coverage: PolicyCoverageAgeInput | null | undefined,
  asOfDate: string | Date,
): PolicyCoverageAgeResult {
  if (!coverage || coverage.state !== 'defined') {
    return { status: 'not_defined', ageDays: null, banner: null, showCountsAsCurrent: false }
  }
  const rawSnapshotDate = coverage.source_snapshot.snapshot_date?.trim()
  const snapshotMs = rawSnapshotDate ? parseCalendarDayMs(rawSnapshotDate) : null
  const asOfMs = parseCalendarDayMs(asOfDate)
  if (snapshotMs === null || asOfMs === null) {
    return { status: 'not_defined', ageDays: null, banner: null, showCountsAsCurrent: false }
  }

  const ageDays = Math.floor((asOfMs - snapshotMs) / MS_PER_DAY)
  if (ageDays < 0) {
    return {
      status: 'future_date',
      ageDays,
      banner: `Snapshot date (${rawSnapshotDate}) is in the future relative to the display date. Counts are not presented as current.`,
      showCountsAsCurrent: false,
    }
  }
  const { may_be_out_of_date, out_of_date } = coverage.age_limits_days

  if (ageDays > out_of_date) {
    return {
      status: 'out_of_date',
      ageDays,
      banner: `Out of date: source snapshot is ${ageDays} days old (limit ${out_of_date} days). Counts are not presented as current.`,
      showCountsAsCurrent: false,
    }
  }
  if (ageDays > may_be_out_of_date) {
    return {
      status: 'may_be_out_of_date',
      ageDays,
      banner: `May be out of date: source snapshot is ${ageDays} days old`,
      showCountsAsCurrent: true,
    }
  }
  return {
    status: 'fresh',
    ageDays,
    banner: null,
    showCountsAsCurrent: true,
  }
}
