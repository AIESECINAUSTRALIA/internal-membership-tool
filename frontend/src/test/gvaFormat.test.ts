/** How the Data page formats goal-vs-actual numbers (docs/data-page.md). */
import { describe, expect, it } from 'vitest'

import { formatGva, formatScore, formatValue } from '../lib/gvaFormat'

describe('formats', () => {
  it('shows GvA as a whole percentage and – when missing', () => {
    expect(formatGva(1.3)).toBe('130%')
    expect(formatGva(null)).toBe('–')
  })

  it('shows the score as a percentage only (Tech Lead, 2026-12-29)', () => {
    expect(formatScore(0.9)).toBe('90%')
    expect(formatScore(1.25)).toBe('125%')
    expect(formatScore(null)).toBe('–')
  })

  it('shows a missing average as No data and a missing count as –', () => {
    expect(formatValue(null, 'average')).toBe('No data')
    expect(formatValue(null, 'sum')).toBe('–')
    expect(formatValue(12.5, 'sum')).toBe('12.5')
    expect(formatValue(1234, 'sum')).toBe('1,234')
  })
})
