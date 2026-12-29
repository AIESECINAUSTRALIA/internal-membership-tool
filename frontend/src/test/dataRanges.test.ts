/** The Data page's date presets end today (docs/data-page.md, P10). */
import dayjs from 'dayjs'
import { describe, expect, it } from 'vitest'

import type { Term } from '../api/types'
import { presetRange } from '../lib/dataRanges'

const TODAY = dayjs('2026-12-29')
const TERMS: Term[] = [
  { id: '2', name: '26.2', startDate: '2026-06-01', endDate: '2026-11-30' },
  { id: '3', name: '27.1', startDate: '2026-12-01', endDate: '2027-05-31' },
  { id: '9', name: 'MC 2026/27', startDate: '2026-08-01', endDate: '2027-07-31' },
]

const iso = (range: { start: dayjs.Dayjs; end: dayjs.Dayjs }) => [range.start.format('YYYY-MM-DD'), range.end.format('YYYY-MM-DD')]

describe('presetRange', () => {
  it('this month: the 1st to today', () => {
    expect(iso(presetRange('month', TODAY, TERMS, 'lc'))).toEqual(['2026-12-01', '2026-12-29'])
  })

  it('this term: an LC term for LC people, the MC term for MC', () => {
    expect(iso(presetRange('term', TODAY, TERMS, 'lc'))).toEqual(['2026-12-01', '2026-12-29'])
    expect(iso(presetRange('term', TODAY, TERMS, 'mc'))).toEqual(['2026-08-01', '2026-12-29'])
  })

  it('this term falls back to this month when no term covers today', () => {
    expect(iso(presetRange('term', dayjs('2030-03-10'), TERMS, 'lc'))).toEqual(['2030-03-01', '2030-03-10'])
  })

  it('year to date: 1 January to today', () => {
    expect(iso(presetRange('ytd', TODAY, TERMS, 'lc'))).toEqual(['2026-01-01', '2026-12-29'])
  })
})
