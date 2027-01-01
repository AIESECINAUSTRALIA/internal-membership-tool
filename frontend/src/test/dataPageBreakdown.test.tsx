/**
 * The Data page's selected metric (MVP step 5): its breakdown one level down, and its
 * chart over time with a table alternative.
 *
 * The API is the mock, wrapped so the report, breakdown and series are fixed by hand.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import dayjs from 'dayjs'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { Api, GvaBreakdown, GvaLine, GvaReport, GvaSeries, GvaTarget } from '../api/types'
import { DataPage } from '../pages/DataPage'

const TODAY = dayjs('2026-12-29')

const target = (level: GvaTarget['level'], label: string, ids: Partial<GvaTarget> = {}): GvaTarget => ({
  level, lcId: null, functionId: null, teamId: null, membershipId: null, label, ...ids,
})
const AUSTRALIA = target('australia', 'Australia')
const MU = target('lc', 'MU', { lcId: '7' })
const OGV = target('function', 'oGV', { lcId: '7', functionId: '5' })
const TEAM_A = target('team', 'Team A', { teamId: '3' })

const line = (key: string, label: string, goal: number, actual: number): GvaLine => ({
  metricKey: key, label, unit: 'count', aggregation: 'sum', lowerIsBetter: false,
  goal, actual, gva: actual / goal, gap: actual - goal, category: null, functionKeys: [],
})
const IC = line('initial_contact', 'Initial Contact', 10, 13)
const FC = line('final_contact', 'Final Contact', 4, 2)

const reportFor = (view: GvaReport['target'], path: GvaTarget[]): GvaReport => ({
  start: '2026-12-01', end: '2026-12-29', target: view, path,
  productivity: [{ functionId: '5', functionKey: 'ogv', label: 'oGV', score: 0.9, lines: [IC, FC], homeMetricKey: null, chartGroup: null }],
  performance: [], conversions: [], lastSyncedAt: null, homeMetricKey: null,
})

const BREAKDOWN: GvaBreakdown = {
  level: 'team',
  metric: IC,
  rows: [
    { target: TEAM_A, label: 'Team A', headcount: 4, goal: 6, actual: 9, gva: 1.5, gap: 3 },
    { target: null, label: 'Not in a team', headcount: 2, goal: 4, actual: 4, gva: 1, gap: 0 },
  ],
}

const WEEKLY: GvaSeries = {
  grain: 'week',
  points: [
    { start: '2026-12-01', end: '2026-12-06', actual: 3, goal: 2 },
    { start: '2026-12-07', end: '2026-12-13', actual: 5, goal: 2.5 },
  ],
}

async function setup(series: GvaSeries = WEEKLY) {
  const mock = createMockApi({ persona: 'mcvp', latencyMs: 0 })
  await mock.signIn()
  const getGva = vi.fn(async (view: { level?: string }) =>
    view.level === 'team' ? reportFor(TEAM_A, [AUSTRALIA, MU, OGV, TEAM_A]) : reportFor(OGV, [AUSTRALIA, MU, OGV]),
  )
  const getGvaBreakdown = vi.fn(async (_view: unknown, metricKey: string) => ({
    ...BREAKDOWN,
    metric: metricKey === FC.metricKey ? FC : IC,
  }))
  const getGvaSeries = vi.fn(async () => series)
  const api: Api = { ...mock, getGva, getGvaBreakdown, getGvaSeries }
  render(
    <MemoryRouter>
      <AppProviders api={api}>
        <DataPage today={TODAY} />
      </AppProviders>
    </MemoryRouter>,
  )
  await screen.findByRole('table', { name: 'oGV' })
  return { getGva, getGvaBreakdown, getGvaSeries }
}

beforeEach(() => sessionStorage.clear())

describe('Data page: the selected metric', () => {
  it('selecting a metric shows its breakdown and chart', async () => {
    const { getGvaBreakdown, getGvaSeries } = await setup()
    // The first metric is selected to begin with.
    expect(await screen.findByRole('table', { name: 'Initial Contact by team' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Final Contact' }))
    await waitFor(() => expect(getGvaBreakdown).toHaveBeenLastCalledWith(expect.anything(), 'final_contact', '2026-12-01', '2026-12-29'))
    expect(getGvaSeries).toHaveBeenLastCalledWith(expect.anything(), 'final_contact', '2026-12-01', '2026-12-29')
    expect(await screen.findByRole('heading', { name: /Final Contact over time/ })).toBeInTheDocument()
  })

  it('drilling into a breakdown row changes the view and the breadcrumb', async () => {
    const { getGva } = await setup()
    const table = await screen.findByRole('table', { name: 'Initial Contact by team' })
    fireEvent.click(within(table).getByRole('button', { name: 'Team A' }))
    await waitFor(() => expect(getGva).toHaveBeenLastCalledWith({ level: 'team', teamId: '3' }, '2026-12-01', '2026-12-29'))
    const crumbs = await screen.findByRole('navigation', { name: 'View' })
    await waitFor(() => expect(within(crumbs).getByText('Team A')).toHaveAttribute('aria-current', 'page'))
  })

  it('a Not in a team row is not a button', async () => {
    await setup()
    const table = await screen.findByRole('table', { name: 'Initial Contact by team' })
    expect(within(table).getByText('Not in a team')).toBeInTheDocument()
    expect(within(table).queryByRole('button', { name: 'Not in a team' })).not.toBeInTheDocument()
    const row = within(table).getByRole('row', { name: /Not in a team/ })
    expect(within(row).getByText('2')).toBeInTheDocument()
  })

  it('the chart has a table alternative with the same points', async () => {
    await setup()
    fireEvent.click(await screen.findByRole('button', { name: 'Show as table' }))
    const table = await screen.findByRole('table', { name: 'Initial Contact over time' })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(3) // header + two weeks
    expect(within(rows[2]).getByText('5')).toBeInTheDocument()
    expect(within(rows[2]).getByText('2.5')).toBeInTheDocument()
  })

  it('a month-grain series says it is monthly', async () => {
    await setup({ grain: 'month', points: [{ start: '2026-12-01', end: '2026-12-29', actual: 7, goal: 8 }] })
    expect(await screen.findByText(/by month/)).toBeInTheDocument()
  })
})
