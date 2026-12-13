import { type ScenarioConfig, type Urgency } from '../types'
import { DEMO_TODAY } from './demoClock'
import { normalizeDateToIso } from './parityDates'

export interface DerivedCaseDeadline {
  eventLabel: string | null
  eventDateIso: string | null
  windowDays: number | null
  source: string
  dueDateIso: string | null
  deadline: string
  urgency: Urgency
}

const SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] as const
const CIGNA_APPEAL_WINDOW_DAYS = 180

function isoToUtcDay(iso: string): number {
  const [y, m, d] = iso.split('-').map(Number)
  return Math.floor(Date.UTC(y, m - 1, d) / 86_400_000)
}

function addDaysIso(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dt = new Date(Date.UTC(y, m - 1, d + days))
  return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, '0')}-${String(dt.getUTCDate()).padStart(2, '0')}`
}

function formatShortDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return `${SHORT_MONTHS[m - 1]} ${d}, ${y}`
}

function noDeadline(source: string): DerivedCaseDeadline {
  return {
    eventLabel: null,
    eventDateIso: null,
    windowDays: null,
    source,
    dueDateIso: null,
    deadline: '',
    urgency: 'later',
  }
}

function formatWindowLabel(deltaDays: number, dueDateIso: string): { deadline: string; urgency: Urgency } {
  if (deltaDays < 0) return { deadline: `Window closed ${formatShortDate(dueDateIso)}`, urgency: 'today' }
  if (deltaDays === 0) return { deadline: 'Due today', urgency: 'today' }
  if (deltaDays === 1) return { deadline: 'Due tomorrow', urgency: 'soon' }
  if (deltaDays <= 3) return { deadline: `Due in ${deltaDays} days`, urgency: 'soon' }
  return { deadline: `Appeal by ${formatShortDate(dueDateIso)}`, urgency: 'later' }
}

/** Derive a case row's deadline and urgency from a dated scenario event + stated rule window against DEMO_TODAY. */
export function deriveCaseDeadline(
  scenario: ScenarioConfig | undefined,
  anchorToday = DEMO_TODAY,
): DerivedCaseDeadline {
  if (!scenario) return noDeadline('No scenario data')
  if (scenario.lifecycle === 'initial_pa') {
    return noDeadline('No payer filing deadline for unfiled commercial initial PA (regulatoryClocks.ts: commercial benefit/plan rule unverified)')
  }
  const denialEvent = scenario.timeline?.find(e => e.label === 'Denial' && e.date && e.date !== 'Pending')
  if (denialEvent && scenario.plan.toLowerCase().includes('cigna')) {
    const eventDateIso = normalizeDateToIso(denialEvent.date)
    const dueDateIso = addDaysIso(eventDateIso, CIGNA_APPEAL_WINDOW_DAYS)
    const deltaDays = isoToUtcDay(dueDateIso) - isoToUtcDay(normalizeDateToIso(anchorToday))
    const { deadline, urgency } = formatWindowLabel(deltaDays, dueDateIso)
    return {
      eventLabel: denialEvent.label,
      eventDateIso,
      windowDays: CIGNA_APPEAL_WINDOW_DAYS,
      source: 'Cigna commercial internal appeal window (180 calendar days from denial; doc-denial / 29 CFR 2560.503-1(h)(3)(i))',
      dueDateIso,
      deadline,
      urgency,
    }
  }
  return noDeadline('No dated payer deadline window stated in scenario')
}

export function clientDeadlineFields(
  scenario: ScenarioConfig | undefined,
  anchorToday = DEMO_TODAY,
): { deadline: string; urgency: Urgency } {
  const { deadline, urgency } = deriveCaseDeadline(scenario, anchorToday)
  return { deadline, urgency }
}
