/**
 * Home's blocks (step 7): the goal-vs-actual tiles and the exchange snapshot, drawn
 * from a Data page report fixed by hand.
 */
import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { GvaGroup, GvaLine, GvaReport, GvaTarget } from '../api/types'
import { ExchangeSnapshot } from '../components/home/ExchangeSnapshot'
import { GvaTiles } from '../components/home/GvaTiles'

const target = (level: GvaTarget['level'], label: string): GvaTarget => ({
  level, lcId: '7', functionId: null, teamId: null, membershipId: null, label,
})
const line = (metricKey: string, label: string, goal: number | null, actual: number): GvaLine => ({
  metricKey, label, unit: 'count', aggregation: 'sum', lowerIsBetter: false,
  goal, actual, gva: goal ? actual / goal : null, gap: goal ? actual - goal : null,
  category: null, functionKeys: [],
})
const group = (key: string, label: string, score: number | null, lines: GvaLine[] = []): GvaGroup => ({
  functionId: key, functionKey: key, label, score, lines, homeMetricKey: null, chartGroup: null,
})
const report = (over: Partial<GvaReport>): GvaReport => ({
  start: '2026-12-01', end: '2026-12-30', target: target('function', 'oGV'), path: [],
  productivity: [], performance: [], conversions: [], lastSyncedAt: null, homeMetricKey: null,
  ...over,
})

function show(ui: React.ReactElement) {
  render(<AppProviders api={createMockApi({ latencyMs: 0 })}>{ui}</AppProviders>)
}

describe('GvaTiles', () => {
  it('a function view shows its Productivity Score and one tile per tracked metric', () => {
    show(<GvaTiles report={report({
      productivity: [group('ogv', 'oGV', 0.9, [
        line('initial_contact', 'Initial Contact', 20, 26),
        line('ec_booked', 'EC Booked', null, 4),
      ])],
    })} />)
    const score = screen.getByRole('region', { name: 'Productivity Score' })
    expect(within(score).getByText('90%')).toBeInTheDocument()
    const ic = screen.getByRole('region', { name: 'Initial Contact' })
    expect(within(ic).getByText('26')).toBeInTheDocument()
    expect(within(ic).getByText('Goal 20 · GvA 130%')).toBeInTheDocument()
    const ec = screen.getByRole('region', { name: 'EC Booked' })
    expect(within(ec).getByText('Goal – · GvA –')).toBeInTheDocument()
  })

  it("an LC view shows one tile per function with that function's score", () => {
    show(<GvaTiles report={report({
      target: target('lc', 'MU'),
      productivity: [group('ogv', 'oGV', 0.9), group('bnm', 'BnM', null)],
    })} />)
    expect(within(screen.getByRole('region', { name: 'oGV' })).getByText('90%')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'BnM' })).getByText('–')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Productivity Score' })).not.toBeInTheDocument()
  })
})

describe('ExchangeSnapshot', () => {
  const funnel = ['applied', 'accepted', 'approved', 'realised'].map((stage, i) =>
    line(`expa_ogv_${stage}`, `oGV ${['Applications', 'Accepted', 'Approved', 'Realised'][i]}`, 10, 10 - i),
  )

  it('shows a row per product with Total (APL) for each stage', () => {
    show(<ExchangeSnapshot report={report({ performance: funnel })} />)
    // Named after the report's month, not "this month": the person may have picked another.
    const table = screen.getByRole('table', { name: 'Exchange in December 2026' })
    expect(within(table).getAllByText('Total (APL)').length).toBeGreaterThan(0)
    expect(within(table).getByRole('rowheader', { name: 'oGV' })).toBeInTheDocument()
  })

  it('shows nothing for a team view, which has no exchange numbers', () => {
    show(<ExchangeSnapshot report={report({ target: target('team', 'Team A') })} />)
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
})
