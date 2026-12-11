// Binning for the acquisition timeline (pure, unit-tested).

import { compareLevels } from './levels'
import type { Timeline } from './types'

const MAX_MONTH_BINS = 72
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export interface Bin {
  key: string
  label: string
  from: string // yyyy-mm-dd
  to: string
  counts: [string, number][] // level, count; in processing order
  total: number
}

function lastDay(year: number, month: number): string {
  const d = new Date(Date.UTC(year, month, 0)).getUTCDate() // month is 1-based here
  return `${String(year)}-${String(month).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

/** One bar per month, or per year when the archive spans more than six years. */
export function buildBins(data: Timeline): Bin[] {
  if (data.months.length === 0) return []
  const byMonth = new Map(data.months.map((m) => [m.month, m.counts]))
  const [y0, m0] = data.months[0].month.split('-').map(Number)
  const [y1, m1] = data.months[data.months.length - 1].month.split('-').map(Number)
  const span = (y1 - y0) * 12 + (m1 - m0) + 1
  const bins: Bin[] = []
  const add = (key: string, label: string, from: string, to: string, maps: Record<string, number>[]) => {
    const merged = new Map<string, number>()
    for (const m of maps) for (const [lv, n] of Object.entries(m)) merged.set(lv, (merged.get(lv) ?? 0) + n)
    const counts = [...merged.entries()].sort(([a], [b]) => compareLevels(a, b))
    bins.push({ key, label, from, to, counts, total: counts.reduce((s, [, n]) => s + n, 0) })
  }
  if (span <= MAX_MONTH_BINS) {
    for (let i = 0; i < span; i++) {
      const y = y0 + Math.floor((m0 - 1 + i) / 12)
      const m = ((m0 - 1 + i) % 12) + 1
      const key = `${String(y)}-${String(m).padStart(2, '0')}`
      const counts = byMonth.get(key)
      add(key, `${MONTHS[m - 1]} ${String(y)}`, `${key}-01`, lastDay(y, m), counts ? [counts] : [])
    }
  } else {
    for (let y = y0; y <= y1; y++) {
      const maps = data.months.filter((mo) => mo.month.startsWith(`${String(y)}-`)).map((mo) => mo.counts)
      add(String(y), String(y), `${String(y)}-01-01`, `${String(y)}-12-31`, maps)
    }
  }
  return bins
}

/** Whether a bar falls (at least partly) inside the date filter; '' means open-ended. */
export function overlaps(bin: Pick<Bin, 'from' | 'to'>, from: string, to: string): boolean {
  return (!from || bin.to >= from) && (!to || bin.from <= to)
}
