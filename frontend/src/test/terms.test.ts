/**
 * Full-year LC terms for VPs and LCPs (Tech Lead, 2026-12-24): an LCVP or LCP serves a
 * whole LC year, "27" = 27.1 + 27.2, not one half-year term.
 */
import { describe, expect, it } from 'vitest'

import type { Position, Term } from '../api/types'
import { defaultFullYear, fullYearTerms, servesFullYear } from '../lib/terms'

const TERMS: Term[] = [
  { id: '1', name: '26.1', startDate: '2025-12-01', endDate: '2026-05-31' },
  { id: '2', name: '26.2', startDate: '2026-06-01', endDate: '2026-11-30' },
  { id: '3', name: '27.1', startDate: '2026-12-01', endDate: '2027-05-31' },
  { id: '4', name: '27.2', startDate: '2027-06-01', endDate: '2027-11-30' },
  { id: '5', name: '28.1', startDate: '2027-12-01', endDate: '2028-05-31' },
  { id: '9', name: 'MC 2026/27', startDate: '2026-08-01', endDate: '2027-07-31' },
]

const position = (key: string, level: 'lc' | 'mc', holdsTeam: boolean): Position => ({
  key, label: key, level, rank: 1, canAddSameRank: false, presidential: false, homeChartScope: 'team', holdsTeam,
})

describe('fullYearTerms', () => {
  it('pairs YY.1 with YY.2 into one full year that starts with .1 and ends with .2', () => {
    expect(fullYearTerms(TERMS)[0]).toEqual({
      id: 'year-26', name: '26 (full year)', firstTermId: '1', startDate: '2025-12-01', endDate: '2026-11-30',
    })
  })

  it('skips a year that lacks either half, and ignores MC terms', () => {
    expect(fullYearTerms(TERMS).map((y) => y.name)).toEqual(['26 (full year)', '27 (full year)'])
  })
})

describe('defaultFullYear', () => {
  const years = fullYearTerms(TERMS)

  it('is the year covering today', () => {
    expect(defaultFullYear(years, '2026-12-24')?.name).toBe('27 (full year)')
  })

  it('else the next year to start', () => {
    expect(defaultFullYear(years, '2025-11-15')?.name).toBe('26 (full year)')
    expect(defaultFullYear(years, '2028-01-10')).toBeUndefined()
  })
})

describe('servesFullYear', () => {
  it('is true for LC positions that hold no team (LCVP, LCP), false otherwise', () => {
    expect(servesFullYear(position('lcvp', 'lc', false))).toBe(true)
    expect(servesFullYear(position('lcp', 'lc', false))).toBe(true)
    expect(servesFullYear(position('member', 'lc', true))).toBe(false)
    expect(servesFullYear(position('team_leader', 'lc', true))).toBe(false)
    expect(servesFullYear(position('mcvp', 'mc', false))).toBe(false)
  })
})
