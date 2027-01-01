/**
 * Weeks run Monday to Sunday (Tech Lead, 2026-12-10), as in
 * `backend/app/core/weeks.py`. A week is named by its Monday, as an ISO date.
 * Plain dates only, no timezones.
 */
import dayjs from 'dayjs'

import type { IsoDate } from '../api/types'

const ISO = 'YYYY-MM-DD'

/** The Monday of the week holding `day`. dayjs counts Sunday as 0. */
export function weekOf(day: IsoDate): IsoDate {
  const d = dayjs(day)
  const daysSinceMonday = (d.day() + 6) % 7
  return d.subtract(daysSinceMonday, 'day').format(ISO)
}

/** The Monday `n` weeks after (or, for a negative `n`, before) `start`. */
export function shiftWeeks(start: IsoDate, n: number): IsoDate {
  return dayjs(start).add(n * 7, 'day').format(ISO)
}

/** "14–20 Dec 2026", "30 Nov – 6 Dec 2026", "28 Dec 2026 – 3 Jan 2027": only what
 * differs between the two ends, the same text the backend sends (`Week.label`). */
export function weekLabel(start: IsoDate): string {
  const from = dayjs(start)
  const to = from.add(6, 'day')
  if (from.year() !== to.year()) {
    return `${from.format('D MMM YYYY')} – ${to.format('D MMM YYYY')}`
  }
  if (from.month() !== to.month()) {
    return `${from.format('D MMM')} – ${to.format('D MMM YYYY')}`
  }
  return `${from.date()}–${to.format('D MMM YYYY')}`
}

/** The Mondays of the weeks that belong to `month` (any day of it): a week belongs to
 * the month its Monday is in, as for weekly goals (backend `KpiWeekGoal`). */
export function mondaysOf(month: IsoDate): IsoDate[] {
  const first = dayjs(month).startOf('month')
  const firstMonday = first.add((8 - first.day()) % 7, 'day')
  const mondays: IsoDate[] = []
  for (let d = firstMonday; d.month() === first.month(); d = d.add(7, 'day')) mondays.push(d.format(ISO))
  return mondays
}
