/**
 * What counts as a number in a Tracking or goal box. Kept apart from the box
 * component so the rule can be tested and reused on its own.
 *
 * Whole numbers only (Tech Lead, 2026-12-29): every tracked number is a count or a
 * whole NPS score. The server applies the same rule.
 */
import type { TrackingMetric } from '../api/types'

export type ParsedCell = { ok: true; value: number | null } | { ok: false; error: string }

/** Optional minus, then digits. No "1,5", no "1e3", no "2.5". */
const WHOLE = /^-?\d+$/

/**
 * Reads what was typed into a box. An empty box is `null`, meaning "not reported",
 * which is different from 0 (decision D2). Limits come from the metric's catalog entry
 * (counts have min 0; NPS runs from -100 to 100).
 */
export function parseCellInput(text: string, metric: Pick<TrackingMetric, 'min' | 'max'>): ParsedCell {
  const trimmed = text.trim()
  if (trimmed === '') return { ok: true, value: null }
  if (!WHOLE.test(trimmed)) return { ok: false, error: 'Enter a whole number, like 3' }

  const value = Number(trimmed)
  const { min, max } = metric
  const tooLow = min !== null && value < min
  const tooHigh = max !== null && value > max
  if (tooLow || tooHigh) {
    if (min !== null && max !== null) return { ok: false, error: `Enter a number from ${min} to ${max}` }
    if (min !== null) return { ok: false, error: `Enter a number of ${min} or more` }
    return { ok: false, error: `Enter a number of ${max} or less` }
  }
  return { ok: true, value }
}
