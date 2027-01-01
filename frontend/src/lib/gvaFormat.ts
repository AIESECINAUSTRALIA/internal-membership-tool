/**
 * How the Data page formats goal-vs-actual numbers (docs/data-page.md).
 *
 * GvA is Actual ÷ Goal as a ratio (1.3 = 130%), shown as a plain percentage. There is no
 * On track / Behind label or colour (Tech Lead, 2026-12-29): the number speaks for itself.
 */
import type { GvaLine } from '../api/types'

/** The value columns every Data page table shows, in order. */
export const LINE_COLUMNS = ['Goal', 'Actual', 'GvA', 'GAP'] as const

const percent = (ratio: number) => `${Math.round(ratio * 100)}%`

/** GvA as a whole percentage, "–" when there's none (no goal, or a goal of 0). */
export function formatGva(gva: number | null): string {
  return gva === null ? '–' : percent(gva)
}

/** The Productivity Score: the average GvA, as a percentage. */
export function formatScore(score: number | null): string {
  return score === null ? '–' : percent(score)
}

/** A goal, actual or GAP. A missing average or latest value is "No data"; a missing count "–". */
export function formatValue(value: number | null, aggregation: GvaLine['aggregation']): string {
  if (value === null) return aggregation === 'sum' ? '–' : 'No data'
  return value.toLocaleString('en-AU', { maximumFractionDigits: 2 })
}
