/**
 * The Data page (MVP step 5): tables, labels, presets and the breadcrumb.
 *
 * The mock API is wrapped so `getGva` returns a fixed report: the numbers in these tests
 * are chosen by hand, not by the mock's generator.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import dayjs from 'dayjs'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { HttpError } from '../api/http/httpApi'
import { createMockApi } from '../api/mock/mockApi'
import type { Api, GvaLine, GvaReport, GvaTarget } from '../api/types'
import { DataPage } from '../pages/DataPage'

const TODAY = dayjs('2026-12-29')

const target = (level: GvaTarget['level'], label: string, lcId: string | null = null): GvaTarget => ({
  level, lcId, functionId: null, teamId: null, membershipId: null, label,
})
const AUSTRALIA = target('australia', 'Australia')
const MU = target('lc', 'MU', '7')

const line = (key: string, label: string, goal: number | null, actual: number | null, extra: Partial<GvaLine> = {}): GvaLine => ({
  metricKey: key, label, unit: 'count', aggregation: 'sum', lowerIsBetter: false, goal, actual,
  gva: goal && actual !== null && goal > 0 ? actual / goal : null, gap: goal !== null && actual !== null ? actual - goal : null,
  category: null, functionKeys: [],
  ...extra,
})

const REPORT: GvaReport = {
  start: '2026-12-01',
  end: '2026-12-29',
  target: MU,
  path: [AUSTRALIA, MU],
  productivity: [
    {
      functionId: '5', functionKey: 'ogv', label: 'oGV', score: 0.9, homeMetricKey: null, chartGroup: null,
      lines: [
        line('initial_contact', 'Initial Contact', 10, 13),
        line('event_nps', 'Event NPS', null, null, { aggregation: 'average' }),
      ],
    },
    { functionId: '6', functionKey: 'bnm', label: 'BnM', score: null, homeMetricKey: null, chartGroup: null, lines: [line('posts_created', 'Posts Created', 5, 2)] },
  ],
  performance: [
    line('expa_ogv_applied', 'oGV Applications', 20, 15),
    line('expa_ogv_pt_open_app', 'oGV Process Time Open→App', 10, 13, { lowerIsBetter: true, aggregation: 'average', unit: 'days' }),
  ],
  conversions: [{ product: 'ogv', fromStage: 'applied', toStage: 'accepted', rate: 0.5 }],
  lastSyncedAt: '2026-12-29T06:00:00Z',
  homeMetricKey: null,
}

async function setup(overrides: Partial<Api> = {}) {
  const mock = createMockApi({ persona: 'mcvp', latencyMs: 0 })
  await mock.signIn()
  const getGva = vi.fn(async () => REPORT)
  const getExchangePeople = vi.fn(mock.getExchangePeople)
  const api: Api = { ...mock, getGva, getExchangePeople, ...overrides }
  render(
    <MemoryRouter>
      <AppProviders api={api}>
        <DataPage today={TODAY} />
      </AppProviders>
    </MemoryRouter>,
  )
  await screen.findByRole('table', { name: 'oGV' })
  return { api, getGva }
}

beforeEach(() => sessionStorage.clear())

describe('Data page', () => {
  it('shows one table per function with the score row', async () => {
    await setup()
    const ogv = screen.getByRole('table', { name: 'oGV' })
    expect(within(ogv).getByText('Productivity Score')).toBeInTheDocument()
    expect(within(ogv).getByText('90%')).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'BnM' })).toBeInTheDocument()
  })

  it('shows GvA as a number only, with no status label (Tech Lead, 2026-12-29)', async () => {
    await setup()
    const row = within(screen.getByRole('table', { name: 'oGV' })).getByRole('row', { name: /Initial Contact/ })
    expect(within(row).getByText('130%')).toBeInTheDocument()
    expect(screen.queryByText(/On track|Close|Behind/)).not.toBeInTheDocument()
  })

  it('names the performance columns Total (APL) and People (PPL)', async () => {
    await setup()
    const table = screen.getByRole('table', { name: 'Performance' })
    expect(within(table).getByRole('columnheader', { name: 'Total (APL)' })).toBeInTheDocument()
    expect(within(table).getByRole('columnheader', { name: 'People (PPL)' })).toBeInTheDocument()
  })

  it('shows – and No data instead of NaN', async () => {
    await setup()
    const row = within(screen.getByRole('table', { name: 'oGV' })).getByRole('row', { name: /Event NPS/ })
    expect(within(row).getAllByText('No data').length).toBeGreaterThan(0)
    expect(within(row).getAllByText('–').length).toBeGreaterThan(0)
    expect(document.body.textContent).not.toMatch(/NaN|Infinity/)
  })

  it('keeps the page when unique people are unavailable', async () => {
    await setup({
      getExchangePeople: vi.fn(async () => {
        throw new HttpError('GET', '/api/v1/exchange/people', 503, '{"detail":"no token"}')
      }),
    })
    expect(await screen.findByText(/Unique people unavailable/)).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'oGV' })).toBeInTheDocument()
  })

  it('changing the preset refetches with the new range', async () => {
    const { getGva } = await setup()
    fireEvent.click(screen.getByRole('button', { name: 'Year to date' }))
    await waitFor(() => expect(getGva).toHaveBeenLastCalledWith({ level: 'lc', lcId: '7' }, '2026-01-01', '2026-12-29'))
  })

  it('the breadcrumb moves the view up', async () => {
    const { getGva } = await setup()
    fireEvent.click(within(screen.getByRole('navigation', { name: 'View' })).getByRole('button', { name: 'Australia' }))
    await waitFor(() => expect(getGva).toHaveBeenLastCalledWith({ level: 'australia' }, '2026-12-01', '2026-12-29'))
  })

  it('says the numbers are updating while a new range loads (final review)', async () => {
    let calls = 0
    await setup({
      getGva: vi.fn(async () => {
        calls += 1
        return calls === 1 ? REPORT : new Promise<GvaReport>(() => {})
      }),
    })
    fireEvent.click(screen.getByRole('button', { name: 'Year to date' }))
    expect(await screen.findByText(/Updating the numbers/)).toBeInTheDocument()
  })

  it('hides the old numbers when the new range fails to load (final review)', async () => {
    let calls = 0
    await setup({
      getGva: vi.fn(async () => {
        calls += 1
        if (calls === 1) return REPORT
        throw new Error('Server unavailable')
      }),
    })
    fireEvent.click(screen.getByRole('button', { name: 'Year to date' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/Server unavailable/)
    expect(screen.queryByRole('table', { name: 'oGV' })).not.toBeInTheDocument()
  })
})
