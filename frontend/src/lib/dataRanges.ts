/**
 * The Data page's date presets (docs/data-page.md, P10). They end **today**, not at the
 * end of the month or term, so goals are prorated to the same day as the actuals and a
 * mid-month GvA is fair.
 */
import type { Dayjs } from 'dayjs'
import dayjs from 'dayjs'

import type { Term } from '../api/types'

export type DataPreset = 'month' | 'term' | 'ytd'

export const PRESET_LABELS: Record<DataPreset, string> = {
  month: 'This month',
  term: 'This term',
  ytd: 'Year to date',
}

// MC terms are named "MC 2026/27"; LC terms "27.1" (docs/mvp-definition.md section 11).
const isMcTerm = (term: Term) => term.name.startsWith('MC')

export function presetRange(
  preset: DataPreset,
  today: Dayjs,
  terms: readonly Term[],
  termLevel: 'lc' | 'mc',
): { start: Dayjs; end: Dayjs } {
  const end = today.startOf('day')
  if (preset === 'ytd') return { start: end.startOf('year'), end }
  if (preset === 'term') {
    const iso = end.format('YYYY-MM-DD')
    const term = terms.find(
      (t) => isMcTerm(t) === (termLevel === 'mc') && t.startDate <= iso && iso <= t.endDate,
    )
    // No term covers today (a gap in the terms table): fall back to this month.
    if (term) return { start: dayjs(term.startDate), end }
  }
  return { start: end.startOf('month'), end }
}
