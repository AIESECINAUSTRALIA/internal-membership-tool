/**
 * Full-year LC terms (Tech Lead, 2026-12-24).
 *
 * LC terms are half-years: "27.1" (1 Dec – 31 May) and "27.2" (1 Jun – 30 Nov), named by
 * the year they mostly fall in. Members and Team Leaders join for one of them, but an LCVP
 * or LCP serves the whole LC year. Rather than store a third kind of term, Add member
 * offers "27 (full year)": the dates from 27.1's start to 27.2's end, filed under 27.1
 * (the backend only needs the term to cover the start date).
 */
import type { IsoDate, Position, Term } from '../api/types'

export interface FullYearTerm {
  id: string
  name: string
  /** The term the membership is filed under: the year's first half. */
  firstTermId: string
  startDate: IsoDate
  endDate: IsoDate
}

const HALF_TERM = /^(\d+)\.([12])$/

/** One full year per LC year that has both halves ("YY.1" and "YY.2"), oldest first.
 * MC terms ("MC 2026/27") and a year missing a half are left out. */
export function fullYearTerms(terms: readonly Term[]): FullYearTerm[] {
  const halves = new Map<string, { first?: Term; second?: Term }>()
  for (const term of terms) {
    const match = HALF_TERM.exec(term.name)
    if (!match) continue
    const [, year, half] = match
    const pair = halves.get(year) ?? {}
    if (half === '1') pair.first = term
    else pair.second = term
    halves.set(year, pair)
  }
  const years: FullYearTerm[] = []
  for (const [year, { first, second }] of halves) {
    if (!first || !second) continue
    years.push({
      id: `year-${year}`,
      name: `${year} (full year)`,
      firstTermId: first.id,
      startDate: first.startDate,
      endDate: second.endDate,
    })
  }
  return years.sort((a, b) => a.startDate.localeCompare(b.startDate))
}

/** The year to preselect: the one covering today, else the next one to start. */
export function defaultFullYear(years: readonly FullYearTerm[], today: IsoDate): FullYearTerm | undefined {
  return (
    years.find((y) => y.startDate <= today && today <= y.endDate) ??
    years.find((y) => y.startDate > today)
  )
}

/** LC positions that hold no team (LCVP, LCP) serve a whole LC year. Decided by the
 * position's settings, not its key, so a renamed or new position follows the same rule. */
export function servesFullYear(position: Position | undefined): boolean {
  return position?.level === 'lc' && !position.holdsTeam
}
