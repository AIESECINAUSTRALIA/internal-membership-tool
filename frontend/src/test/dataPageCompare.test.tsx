/**
 * The Metrics field on the Data page (docs/data-page.md, "Comparing metrics"): more metrics on
 * the selected metric's chart, never mixing weeks and months. The breakdown stays the
 * selected metric's. Mock API, signed in as an LCVP (one function view, oGV).
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import dayjs from 'dayjs'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { Api } from '../api/types'
import { DataPage } from '../pages/DataPage'

const TODAY = dayjs('2026-12-30')

async function setup(monthlyKeys: string[] = []) {
  const mock = createMockApi({ persona: 'lcvp', latencyMs: 0, today: () => '2026-12-30' })
  await mock.signIn()
  // Some numbers only exist by month (EXPA sign-ups, process times): the mock is told which.
  const getGvaSeries = vi.fn(((view, key, start, end, grain) =>
    mock.getGvaSeries(view, key, start, end, monthlyKeys.includes(key) ? 'month' : grain)) as Api['getGvaSeries'])
  render(
    <MemoryRouter>
      <AppProviders api={{ ...mock, getGvaSeries }}>
        <DataPage today={TODAY} />
      </AppProviders>
    </MemoryRouter>,
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Initial Contact' }))
  // The mock names the breakdown's metric in lower case; the real API sends the catalog label.
  await screen.findByRole('heading', { name: /^initial contact over time$/i })
  return { getGvaSeries }
}

function compareWith(name: RegExp) {
  fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Metrics' }))
  fireEvent.click(screen.getByRole('option', { name }))
  fireEvent.keyDown(screen.getByRole('combobox', { name: 'Metrics' }), { key: 'Escape' })
}
const firstColumn = () => {
  fireEvent.click(screen.getByRole('button', { name: 'Show as table' }))
  return within(screen.getByRole('table', { name: /over time/ })).getAllByRole('columnheader')[0].textContent
}

beforeEach(() => sessionStorage.clear())

describe('Data page: the Metrics field', () => {
  it('two weekly metrics stay weekly', async () => {
    await setup()
    compareWith(/^EC Sat/)
    expect(await screen.findByRole('heading', { name: 'Initial Contact and EC Sat over time' })).toBeInTheDocument()
    expect(firstColumn()).toBe('Week')
  })

  it('a monthly-only metric makes the whole chart monthly', async () => {
    const { getGvaSeries } = await setup(['expa_ogv_applied'])
    compareWith(/^Applications/)
    expect(await screen.findByRole('heading', { name: 'Initial Contact and oGV Applications over time' })).toBeInTheDocument()
    await waitFor(() =>
      expect(getGvaSeries.mock.calls.some((c) => c[1] === 'initial_contact' && c[4] === 'month')).toBe(true),
    )
    expect(firstColumn()).toBe('Month')
  })

  it('selecting another metric keeps the comparison, and the breakdown follows the selection', async () => {
    await setup()
    compareWith(/^EC Sat/)
    await screen.findByRole('heading', { name: 'Initial Contact and EC Sat over time' })
    fireEvent.click(screen.getByRole('button', { name: 'Final Contact' }))
    expect(await screen.findByRole('heading', { name: 'Final Contact and EC Sat over time' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /^final contact$/i, level: 2 })).toBeInTheDocument()
  })

  it('removing the first metric makes the next one the selected metric', async () => {
    await setup()
    compareWith(/^EC Sat/)
    await screen.findByRole('heading', { name: 'Initial Contact and EC Sat over time' })
    const first = document.querySelector('.MuiChip-root')!
    fireEvent.click(first.querySelector('.MuiChip-deleteIcon')!)
    expect(await screen.findByRole('heading', { name: /^ec sat$/i, level: 2 })).toBeInTheDocument()
  })

  it('removing the last metric deselects it and leaves an empty graph, keeping focus in the field', async () => {
    await setup()
    const field = screen.getByRole('combobox', { name: 'Metrics' })
    field.focus()
    fireEvent.keyDown(field, { key: 'Backspace' })
    expect(await screen.findByRole('heading', { name: 'No metric picked' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Initial Contact' })).toHaveAttribute('aria-pressed', 'false')
    expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Metrics' }))
  })

  it('the field stays on screen while a new selection loads (final review)', async () => {
    await setup()
    fireEvent.click(screen.getByRole('button', { name: 'Show the whole funnel' }))
    expect(screen.getByRole('combobox', { name: 'Metrics' })).toBeInTheDocument()
  })

  it('says so when the selected metric fails to load (final review)', async () => {
    const mock = createMockApi({ persona: 'lcvp', latencyMs: 0, today: () => '2026-12-30' })
    await mock.signIn()
    render(
      <MemoryRouter>
        <AppProviders api={{ ...mock, getGvaBreakdown: vi.fn(async () => { throw new Error('down') }) }}>
          <DataPage today={TODAY} />
        </AppProviders>
      </MemoryRouter>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Initial Contact' }))
    expect(await screen.findByText("We couldn't load this metric's details.")).toBeInTheDocument()
  })

  it('a comparison hidden by another selection is dropped, not brought back (final review)', async () => {
    await setup()
    compareWith(/^EC Sat/)
    await screen.findByRole('heading', { name: 'Initial Contact and EC Sat over time' })
    // A process time (days) can't share a chart with counts: EC Sat is hidden.
    fireEvent.click(screen.getByRole('button', { name: /Process Time Open→App/ }))
    await screen.findByRole('heading', { name: /open.app over time/i, level: 3 })
    fireEvent.click(screen.getByRole('button', { name: 'Initial Contact' }))
    expect(await screen.findByRole('heading', { name: /^initial contact over time$/i })).toBeInTheDocument()
  })

  it('shows the whole funnel', async () => {
    await setup()
    fireEvent.click(screen.getByRole('button', { name: 'Show the whole funnel' }))
    expect(await screen.findByRole('heading', { name: 'Comparing 8 metrics over time' })).toBeInTheDocument()
    // The mock labels a breakdown's metric by its key; the real API sends "oGV Applications".
    expect(await screen.findByRole('heading', { name: 'expa ogv applied', level: 2 })).toBeInTheDocument()
  })
})
