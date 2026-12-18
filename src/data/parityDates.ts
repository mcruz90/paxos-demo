// Date parsing shared by the scenario parity tests.

const MONTH_INDEX: Record<string, string> = {
  Jan: '01', Feb: '02', Mar: '03', Apr: '04', May: '05', Jun: '06',
  Jul: '07', Aug: '08', Sep: '09', Oct: '10', Nov: '11', Dec: '12',
}

/** Parse MM/DD/YYYY, Mon D, YYYY, or YYYY-MM-DD into ISO YYYY-MM-DD without local-TZ drift. */
export function normalizeDateToIso(raw: string): string {
  let y: number
  let m: number
  let d: number
  const iso = raw.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  const slash = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})$/)
  const named = raw.match(/^([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})$/)
  if (iso) {
    y = Number(iso[1])
    m = Number(iso[2])
    d = Number(iso[3])
  } else if (slash) {
    m = Number(slash[1])
    d = Number(slash[2])
    y = Number(slash[3])
  } else if (named && MONTH_INDEX[named[1]]) {
    m = Number(MONTH_INDEX[named[1]])
    d = Number(named[2])
    y = Number(named[3])
  } else {
    throw new Error(`Unrecognized timeline date format: "${raw}"`)
  }
  const dt = new Date(Date.UTC(y, m - 1, d))
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) {
    throw new Error(`Invalid calendar date: "${raw}"`)
  }
  return `${String(y).padStart(4, '0')}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}
