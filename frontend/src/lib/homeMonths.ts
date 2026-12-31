/**
 * Home's months (step 7, docs/home-page.md). Home looks at one month at a time, and its
 * chart at the last 6 or 12 months. Like the Data page's presets, the current month
 * ends **today**: goals are prorated to the same day as the numbers, so a mid-month
 * GvA is fair.
 *
 * Dates are ISO strings ("2026-12-30"), as the API uses.
 */
import dayjs from 'dayjs'

import type { IsoDate } from '../api/types'

const ISO = 'YYYY-MM-DD'

/** The month containing `month` (any day in it), clipped to today if it's this month. */
export function monthRange(month: IsoDate, today: IsoDate): { start: IsoDate; end: IsoDate } {
  const first = dayjs(month).startOf('month')
  const last = first.endOf('month')
  const end = last.isAfter(dayjs(today)) ? dayjs(today) : last
  return { start: first.format(ISO), end: end.format(ISO) }
}

/** The chart's range: from the first day of the month `months - 1` before today's, to today. */
export function chartWindow(today: IsoDate, months: 6 | 12): { start: IsoDate; end: IsoDate } {
  const start = dayjs(today).startOf('month').subtract(months - 1, 'month')
  return { start: start.format(ISO), end: today }
}

/** False for a month after today's: Home never shows a month that hasn't started. */
export function isPickableMonth(month: IsoDate, today: IsoDate): boolean {
  return !dayjs(month).startOf('month').isAfter(dayjs(today).startOf('month'))
}

/** "December 2026". */
export function monthLabel(month: IsoDate): string {
  return dayjs(month).format('MMMM YYYY')
}
