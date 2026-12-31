/**
 * Home (MVP step 7, docs/home-page.md): this month's goal-vs-actual tiles, the exchange
 * snapshot and a 6- or 12-month chart, from the Data page's numbers.
 *
 * The API is the mock, signed in as a persona, with spies on the two reads Home makes.
 * Today is fixed at 30 December 2026.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import dayjs from 'dayjs'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { PersonaKey } from '../api/mock/seed'
import type { Api, GvaReport } from '../api/types'
import { HomePage } from '../pages/HomePage'

const TODAY = '2026-12-30'

async function setup(persona: PersonaKey, overrides: (mock: Api) => Partial<Api> = () => ({})) {
  const mock = createMockApi({ persona, latencyMs: 0, today: () => TODAY })
  await mock.signIn()
  const getGva = vi.fn(mock.getGva)
  const getGvaSeries = vi.fn(mock.getGvaSeries)
  const api: Api = { ...mock, getGva, getGvaSeries, ...overrides(mock) }
  render(
    <MemoryRouter>
      <AppProviders api={api}>
        <HomePage today={dayjs(TODAY)} />
      </AppProviders>
    </MemoryRouter>,
  )
  return { api, getGva, getGvaSeries }
}

/** Waits until `month` is picked (the picker is its heading) and its numbers are loaded. */
async function tilesFor(month: string) {
  await screen.findByRole('heading', { name: month })
  await waitFor(() => expect(screen.queryByText(/Loading your numbers|Updating the numbers/)).not.toBeInTheDocument())
}

/** Opens the month picker from `current` and picks a month by its grid name ("Nov 2026"). */
function pickMonth(current: string, month: string) {
  fireEvent.click(screen.getByRole('button', { name: current }))
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Choose a month' })).getByRole('button', { name: month }))
}

/** The metrics on the chart, as their chips read. */
const chips = () => [...document.querySelectorAll('.MuiChip-label')].map((c) => c.textContent)

beforeEach(() => sessionStorage.clear())

describe('Home', () => {
  it("shows this month's tiles for an LCVP", async () => {
    await setup('lcvp')
    await tilesFor('December 2026')
    expect(screen.getByRole('region', { name: 'Productivity Score' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open the Data page' })).toBeInTheDocument()
  })

  it('a member sees their own numbers, and no Data page link', async () => {
    const { getGva } = await setup('member')
    await tilesFor('December 2026')
    expect(screen.getByText('Your numbers')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Productivity Score' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open the Data page' })).not.toBeInTheDocument()
    expect(getGva.mock.calls[0][0]).toMatchObject({ level: 'member' })
  })

  it('the previous-month arrow moves back one month', async () => {
    const { getGva } = await setup('lcvp')
    await tilesFor('December 2026')
    fireEvent.click(screen.getByRole('button', { name: 'Previous month' }))
    await tilesFor('November 2026')
    await waitFor(() => expect(getGva.mock.calls.at(-1)!.slice(1)).toEqual(['2026-11-01', '2026-11-30']))
    expect(screen.getByRole('button', { name: 'Next month' })).toBeEnabled()
  })

  it('the next-month arrow is off on the current month', async () => {
    await setup('lcvp')
    await tilesFor('December 2026')
    expect(screen.getByRole('button', { name: 'Next month' })).toBeDisabled()
  })

  it('the current month runs to today', async () => {
    const { getGva } = await setup('lcvp')
    await tilesFor('December 2026')
    expect(getGva.mock.calls[0].slice(1)).toEqual(['2026-12-01', TODAY])
  })

  it('picking November reloads the tiles for the whole of November', async () => {
    const { getGva } = await setup('lcvp')
    await tilesFor('December 2026')
    pickMonth('December 2026', 'Nov 2026')
    await tilesFor('November 2026')
    await waitFor(() => expect(getGva.mock.calls.at(-1)!.slice(1)).toEqual(['2026-11-01', '2026-11-30']))
  })

  it("the chart opens on the function's default metric, over 6 months, by month", async () => {
    const { getGvaSeries } = await setup('lcvp')
    await waitFor(() => expect(getGvaSeries).toHaveBeenCalled())
    expect(getGvaSeries.mock.calls[0].slice(1)).toEqual(['ec_sat', '2026-07-01', TODAY, 'month'])
    expect(await screen.findByRole('heading', { name: 'EC Sat over time' })).toBeInTheDocument()
  })

  it("an LCP picks a function, and the chart opens on that function's default", async () => {
    const { getGvaSeries } = await setup('lcp')
    await waitFor(() => expect(getGvaSeries).toHaveBeenCalled())
    expect(getGvaSeries.mock.calls.at(-1)![1]).toBe('accounts_engaged')
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Function' }))
    fireEvent.click(screen.getByRole('option', { name: /oGV/ }))
    await waitFor(() => expect(getGvaSeries.mock.calls.at(-1)![1]).toBe('ec_sat'))
    expect(chips()).toEqual(['EC Sat'])
  })

  it('an LCVP, whose view is one function, picks only the metric', async () => {
    await setup('lcvp')
    await screen.findByRole('combobox', { name: 'Metrics' })
    expect(chips()).toEqual(['EC Sat'])
    expect(screen.queryByRole('combobox', { name: 'Function' })).not.toBeInTheDocument()
  })

  it('compares another metric on the same chart', async () => {
    const { getGvaSeries } = await setup('lcp')
    await waitFor(() => expect(getGvaSeries).toHaveBeenCalled())
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Metrics' }))
    fireEvent.click(within(screen.getByRole('group', { name: /\(oGV\)/ })).getByRole('option', { name: /^EC Sat/ }))
    await waitFor(() => expect(getGvaSeries.mock.calls.some((c) => c[1] === 'ec_sat')).toBe(true))
    expect(await screen.findByRole('heading', { name: 'Accounts Engaged and EC Sat over time' })).toBeInTheDocument()
  })

  it('adding a metric keeps the table view (final review)', async () => {
    await setup('lcvp')
    await screen.findByRole('heading', { name: 'EC Sat over time' })
    fireEvent.click(screen.getByRole('button', { name: 'Show as table' }))
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Metrics' }))
    fireEvent.click(screen.getByRole('option', { name: /^Final Contact/ }))
    expect(await screen.findByRole('table', { name: 'EC Sat and Final Contact over time' })).toBeInTheDocument()
  })

  it('if the main metric fails, the other lines still show (final review)', async () => {
    await setup('lcvp', (mock) => ({
      getGvaSeries: vi.fn(((view, key, start, end, grain) =>
        key === 'ec_sat' ? Promise.reject(new Error('down')) : mock.getGvaSeries(view, key, start, end, grain)) as Api['getGvaSeries']),
    }))
    await screen.findByText("We couldn't load the chart.")
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Metrics' }))
    fireEvent.click(screen.getByRole('option', { name: /^Final Contact/ }))
    expect(await screen.findByText("We couldn't load EC Sat.")).toBeInTheDocument()
    // The line that failed is left out of the chart and its title.
    expect(await screen.findByRole('heading', { name: 'Final Contact over time' })).toBeInTheDocument()
  })

  it('shows the whole oGV funnel', async () => {
    const { getGvaSeries } = await setup('lcvp')
    fireEvent.click(await screen.findByRole('button', { name: 'Show the whole funnel' }))
    expect(await screen.findByRole('heading', { name: 'Comparing 8 metrics over time' })).toBeInTheDocument()
    expect(chips()[0]).toBe('oGV Applications')
    expect(chips()).toHaveLength(8)
    const charted = new Set(getGvaSeries.mock.calls.map((c) => c[1]))
    expect(charted).toContain('expa_ogv_completed')
  })

  it('a compared metric that fails to load is named, and the chart keeps the rest', async () => {
    const { getGvaSeries } = await setup('lcp', (mock) => ({
      getGvaSeries: vi.fn(((view, key, start, end, grain) =>
        key === 'ec_sat' ? Promise.reject(new Error('down')) : mock.getGvaSeries(view, key, start, end, grain)) as Api['getGvaSeries']),
    }))
    void getGvaSeries
    await screen.findByRole('heading', { name: 'Accounts Engaged over time' })
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Metrics' }))
    fireEvent.click(within(screen.getByRole('group', { name: /\(oGV\)/ })).getByRole('option', { name: /^EC Sat/ }))
    expect(await screen.findByText("We couldn't load EC Sat.")).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Accounts Engaged over time' })).toBeInTheDocument()
  })

  it('removing the last metric leaves an empty graph until one is picked', async () => {
    const { getGvaSeries } = await setup('lcvp')
    await screen.findByRole('heading', { name: 'EC Sat over time' })
    const calls = getGvaSeries.mock.calls.length
    fireEvent.keyDown(screen.getByRole('combobox', { name: 'Metrics' }), { key: 'Backspace' })
    expect(await screen.findByRole('heading', { name: 'No metric picked' })).toBeInTheDocument()
    expect(getGvaSeries.mock.calls.length).toBe(calls)
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Metrics' }))
    fireEvent.click(screen.getByRole('option', { name: /^Final Contact/ }))
    expect(await screen.findByRole('heading', { name: 'Final Contact over time' })).toBeInTheDocument()
  })

  it('a member has no funnel to show', async () => {
    await setup('member')
    await screen.findByRole('combobox', { name: 'Metrics' })
    expect(screen.queryByRole('button', { name: 'Show the whole funnel' })).not.toBeInTheDocument()
  })

  it('switching to 12 months reloads the chart from January', async () => {
    const { getGvaSeries } = await setup('lcvp')
    await screen.findByRole('heading', { name: 'EC Sat over time' })
    fireEvent.click(screen.getByRole('button', { name: '12 months' }))
    await waitFor(() => expect(getGvaSeries.mock.calls.at(-1)!.slice(2, 3)).toEqual(['2026-01-01']))
  })

  it("picking a month in the chart's table updates the tiles", async () => {
    const { getGva } = await setup('lcvp')
    await screen.findByRole('heading', { name: 'EC Sat over time' })
    fireEvent.click(screen.getByRole('button', { name: 'Show as table' }))
    // The spoken name starts with the visible text (WCAG 2.5.3, Label in Name).
    fireEvent.click(screen.getByRole('button', { name: 'Show this month: Oct 2026' }))
    await tilesFor('October 2026')
    await waitFor(() => expect(getGva.mock.calls.at(-1)!.slice(1)).toEqual(['2026-10-01', '2026-10-31']))
    const table = screen.getByRole('table', { name: 'EC Sat over time' })
    expect(within(table).getByRole('row', { current: true })).toHaveTextContent('Oct 2026')
  })

  it('an LCP sees the exchange snapshot; a member does not', async () => {
    await setup('lcp')
    expect(await screen.findByRole('table', { name: 'Exchange in December 2026' })).toBeInTheDocument()
  })

  it('a member gets no exchange snapshot', async () => {
    await setup('member')
    await tilesFor('December 2026')
    expect(screen.queryByRole('table', { name: /^Exchange/ })).not.toBeInTheDocument()
  })

  it('while loading, it says which month the numbers on screen are for', async () => {
    let release: (report: GvaReport) => void = () => {}
    let base: Api | null = null
    await setup('lcvp', (mock) => ({
      getGva: vi.fn(async (view, start, end) =>
        start === '2026-11-01'
          ? new Promise<GvaReport>((resolve) => {
              release = resolve
            })
          : (base = mock).getGva(view, start, end),
      ),
    }))
    await tilesFor('December 2026')
    pickMonth('December 2026', 'Nov 2026')
    expect(
      await screen.findByText('Still showing December 2026. Updating the numbers for November 2026…'),
    ).toBeInTheDocument()
    release(await base!.getGva({}, '2026-11-01', '2026-11-30'))
    await waitFor(() => expect(screen.queryByText(/Updating the numbers/)).not.toBeInTheDocument())
  })

  it("a failed report shows its message", async () => {
    await setup('lcvp', () => ({
      getGva: vi.fn(async () => {
        throw new Error('down')
      }),
      getGvaSeries: vi.fn(async () => {
        throw new Error('down')
      }),
    }))
    expect(await screen.findByText("We couldn't load your numbers.")).toBeInTheDocument()
  })

  it('a failed chart keeps the tiles and says so', async () => {
    await setup('lcvp', () => ({
      getGvaSeries: vi.fn(async () => {
        throw new Error('down')
      }),
    }))
    await tilesFor('December 2026')
    expect(await screen.findByText("We couldn't load the chart.")).toBeInTheDocument()
  })
})
