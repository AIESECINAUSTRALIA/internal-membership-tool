import { describe, expect, it } from 'vitest'

import { chartWindow, isPickableMonth, monthLabel, monthRange } from '../lib/homeMonths'

const TODAY = '2026-12-30'

describe("Home's months (step 7)", () => {
  it('the current month runs to today', () => {
    expect(monthRange('2026-12-05', TODAY)).toEqual({ start: '2026-12-01', end: '2026-12-30' })
  })

  it('a past month runs to its last day', () => {
    expect(monthRange('2026-11-15', TODAY)).toEqual({ start: '2026-11-01', end: '2026-11-30' })
  })

  it('the chart window is 6 or 12 whole months, ending today', () => {
    expect(chartWindow(TODAY, 6)).toEqual({ start: '2026-07-01', end: '2026-12-30' })
    expect(chartWindow(TODAY, 12)).toEqual({ start: '2026-01-01', end: '2026-12-30' })
  })

  it('a month after this one cannot be picked', () => {
    expect(isPickableMonth('2027-01-01', TODAY)).toBe(false)
    expect(isPickableMonth('2026-12-31', TODAY)).toBe(true)
    expect(isPickableMonth('2025-03-01', TODAY)).toBe(true)
  })

  it('names a month in full', () => {
    expect(monthLabel('2026-12-01')).toBe('December 2026')
  })
})
