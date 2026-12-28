/** Small Tracking rules shared by the page and the grid. */

import type { IsoDate, TrackingLockReason } from '../api/types'

/** What an empty box shows: a dash, so "not reported" never looks like 0. */
export const EMPTY_MARK = '–'

/** The most weeks the grid shows at once (D1); fewer when they don't fit. */
export const GRID_WEEKS = 6

/** The text shown instead of a grid when there's nothing to track (D16). */
export const NOTHING_TO_TRACK = "There's nothing for you to track here. Use Track someone or Set goals."

/** Puts the primary membership first, keeping the rest in their order. Used for the
 * function switcher, so a person with two functions starts on their main one. */
export function trackingOrder<T extends { isPrimary?: boolean }>(memberships: T[]): T[] {
  return [...memberships.filter((m) => m.isPrimary), ...memberships.filter((m) => !m.isPrimary)]
}

/** What a locked week says, from the reason the server sent. */
export function lockReasonText(reason: TrackingLockReason | null | undefined): string {
  switch (reason) {
    case 'not_started':
      return "This week hasn't started yet."
    case 'outside_membership':
      return "This week is outside this membership's dates."
    case 'closed':
      return 'This week is closed for changes. Ask your team leader or VP.'
    default:
      return "You can't change numbers for this week."
  }
}

/**
 * A weekly goal as the grid shows it: a whole number, or one decimal below 10, so a
 * monthly goal of 10 shows as 2.3 a week rather than 2.258064516.
 */
export function formatGoal(value: number): number {
  return Math.abs(value) < 10 ? Math.round(value * 10) / 10 : Math.round(value)
}

/** What a group is called when its metrics have no heading. */
export const NO_HEADING = 'Other'

/**
 * Metrics grouped under their headings ("Events", "Outreach"...), headings A to Z and
 * metrics without one last, under "Other". Order inside a group is kept.
 *
 * When every metric is in one group the heading is `null`: a single heading over
 * everything says nothing, so the table leaves it out.
 */
export function groupMetrics<M extends { category?: string | null }>(
  metrics: M[],
): { heading: string | null; metrics: M[] }[] {
  const byHeading = new Map<string, M[]>()
  for (const metric of metrics) {
    const heading = metric.category || NO_HEADING
    byHeading.set(heading, [...(byHeading.get(heading) ?? []), metric])
  }
  if (byHeading.size <= 1) return [{ heading: null, metrics }]
  const headings = [...byHeading.keys()].sort((a, b) => {
    if (a === NO_HEADING) return 1
    if (b === NO_HEADING) return -1
    return a.localeCompare(b)
  })
  return headings.map((heading) => ({ heading, metrics: byHeading.get(heading)! }))
}

/** The month Set goals opens on in Per week: this month when it's in the sheet,
 * otherwise the sheet's first. `months` are 1sts of months. */
export function openingMonth(months: IsoDate[], today: IsoDate): IsoDate {
  const thisMonth = `${today.slice(0, 7)}-01`
  return months.includes(thisMonth) ? thisMonth : months[0]
}
