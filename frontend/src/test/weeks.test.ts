import { describe, expect, it } from 'vitest'

import { mondaysOf, shiftWeeks, weekLabel, weekOf } from '../lib/weeks'

describe('weeks (Monday to Sunday, like backend/app/core/weeks.py)', () => {
  it('weekOf returns the Monday', () => {
    expect(weekOf('2026-12-31')).toBe('2026-12-28')
    expect(weekOf('2026-12-28')).toBe('2026-12-28')
    expect(weekOf('2027-01-03')).toBe('2026-12-28') // Sunday
  })

  it('weekLabel matches the backend', () => {
    expect(weekLabel('2026-12-14')).toBe('14–20 Dec 2026')
    expect(weekLabel('2026-11-30')).toBe('30 Nov – 6 Dec 2026')
    expect(weekLabel('2026-12-28')).toBe('28 Dec 2026 – 3 Jan 2027')
  })

  it('shiftWeeks moves by whole weeks', () => {
    expect(shiftWeeks('2026-12-28', 1)).toBe('2027-01-04')
    expect(shiftWeeks('2026-12-28', -6)).toBe('2026-11-16')
  })
})

describe('mondaysOf', () => {
  it('lists the weeks whose Monday is in the month', () => {
    // 1 Dec 2026 is a Tuesday, so its week belongs to November.
    expect(mondaysOf('2026-12-01')).toEqual(['2026-12-07', '2026-12-14', '2026-12-21', '2026-12-28'])
    // 1 Feb 2027 is a Monday.
    expect(mondaysOf('2027-02-01')).toEqual(['2027-02-01', '2027-02-08', '2027-02-15', '2027-02-22'])
  })
})
