/**
 * The metric chart with one metric (actual against goal) and with several (actuals only,
 * one colour each; docs/data-page.md, "Comparing metrics").
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { GvaLine, GvaSeries } from '../api/types'
import { MetricChart, type ChartLine } from '../components/data/MetricChart'
import { chartSlots } from '../lib/metricChoices'

const metric = (metricKey: string, label: string): GvaLine => ({
  metricKey, label, category: null, functionKeys: [], unit: 'count', aggregation: 'sum', lowerIsBetter: false,
  goal: null, actual: null, gva: null, gap: null,
})
const series = (actuals: (number | null)[], goals: (number | null)[] = actuals.map(() => null)): GvaSeries => ({
  grain: 'month',
  points: actuals.map((actual, i) => ({
    start: `2026-${String(10 + i).padStart(2, '0')}-01`,
    end: `2026-${String(10 + i).padStart(2, '0')}-28`,
    actual,
    goal: goals[i],
  })),
})

const APL: ChartLine = { metric: metric('apl', 'oGV Applications'), series: series([5, 7, 9], [6, 6, 6]), slot: 0 }
const ACC: ChartLine = { metric: metric('acc', 'oGV Accepted'), series: series([2, null, 4], [3, 3, 3]), slot: 1 }
const APD: ChartLine = { metric: metric('apd', 'oGV Approved'), series: series([1, 0, 2]), slot: 2 }
const REA: ChartLine = { metric: metric('rea', 'oGV Realised'), series: series([0, 1, 1]), slot: 3 }

function show(lines: ChartLine[], onPick?: (start: string) => void) {
  render(
    <AppProviders api={createMockApi({ latencyMs: 0 })}>
      <MetricChart lines={lines} onPick={onPick} />
    </AppProviders>,
  )
}
const table = () => {
  fireEvent.click(screen.getByRole('button', { name: 'Show as table' }))
  return screen.getByRole('table')
}
const headers = () => within(table()).getAllByRole('columnheader').map((h) => h.textContent)

describe('MetricChart', () => {
  it('with one metric, shows actual against goal as before', () => {
    show([APL])
    expect(screen.getByRole('heading', { name: 'oGV Applications over time' })).toBeInTheDocument()
    expect(headers()).toEqual(['Month', 'Actual', 'Goal'])
  })

  it('with two, names both in the title, one column each, and goals at the end', () => {
    show([APL, ACC])
    expect(screen.getByRole('heading', { name: 'oGV Applications and oGV Accepted over time' })).toBeInTheDocument()
    expect(headers()).toEqual(['Month', 'oGV Applications', 'oGV Accepted', 'oGV Applications goal', 'oGV Accepted goal'])
  })

  it('names three in the title, and counts beyond that', () => {
    show([APL, ACC, APD])
    expect(screen.getByRole('heading', { name: 'oGV Applications, oGV Accepted and oGV Approved over time' })).toBeInTheDocument()
  })

  it('counts more than three', () => {
    show([APL, ACC, APD, REA])
    expect(screen.getByRole('heading', { name: 'Comparing 4 metrics over time' })).toBeInTheDocument()
  })

  it('shows a missing number as "–", and 0 as 0', () => {
    show([APL, ACC, APD])
    const november = within(table()).getAllByRole('row')[2]
    expect(within(november).getAllByRole('cell').map((c) => c.textContent).slice(0, 4)).toEqual(['Nov 2026', '7', '–', '0'])
  })

  it('still lets a month be picked from the table', () => {
    const onPick = vi.fn()
    show([APL, ACC], onPick)
    fireEvent.click(within(table()).getByRole('button', { name: 'Show this month: Dec 2026' }))
    expect(onPick).toHaveBeenCalledWith('2026-12-01')
  })
})

describe('MetricChart with no metric', () => {
  it('shows an empty graph and says to pick a metric', () => {
    render(
      <AppProviders api={createMockApi({ latencyMs: 0 })}>
        <MetricChart lines={[]} emptyLabels={['Nov 2026', 'Dec 2026']} />
      </AppProviders>,
    )
    expect(screen.getByRole('heading', { name: 'No metric picked' })).toBeInTheDocument()
    expect(screen.getByText('Pick a metric to show it here.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show as table' })).not.toBeInTheDocument()
  })
})

describe('chartSlots', () => {
  it('gives each new metric the lowest free colour, and keeps the others', () => {
    const first = chartSlots(['a', 'b', 'c', 'd'], new Map())
    expect([...first.entries()]).toEqual([['a', 0], ['b', 1], ['c', 2], ['d', 3]])
    const removed = chartSlots(['a', 'b', 'd'], first)
    expect([...removed.entries()]).toEqual([['a', 0], ['b', 1], ['d', 3]])
    const added = chartSlots(['a', 'b', 'd', 'e'], removed)
    expect(added.get('e')).toBe(2)
  })
})
