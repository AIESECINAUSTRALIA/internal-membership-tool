/**
 * The team table (MVP step 3.3, decision D4): a team leader enters a whole team's
 * numbers for one week, in the weekly meeting. People are rows, metrics are columns.
 * Rendered with the mock API, which follows the backend's rules.
 */
import dayjs from 'dayjs'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { Api, TeamWeek } from '../api/types'
import { TeamWeekTable } from '../components/tracking/TeamWeekTable'
import type { PersonaKey } from '../api/mock/seed'
import { TrackingPage } from '../pages/TrackingPage'
import { weekOf } from '../lib/weeks'

async function signedInTl() {
  const api = createMockApi({ persona: 'tl', latencyMs: 0 })
  await api.signIn()
  const [team] = await api.listTrackableTeams()
  const week = await api.getTeamWeek(team.teamId, weekOf(dayjs().format('YYYY-MM-DD')))
  return { api, team, week }
}

function renderTable(api: Api) {
  render(
    <MemoryRouter>
      <AppProviders api={api}>
        <TeamWeekTable />
      </AppProviders>
    </MemoryRouter>,
  )
}

/** The number cells of one person's row. */
async function rowCells(name: string) {
  const header = await screen.findByRole('rowheader', { name: new RegExp(`^${name}`) })
  return within(header.closest('tr')!).getAllByRole('textbox')
}

const someoneElse = (week: TeamWeek) => week.rows.find((r) => r.access === 'leader')!

beforeEach(() => sessionStorage.clear())

describe('TeamWeekTable', () => {
  it('lists only teams the TL can track', async () => {
    const { api, team } = await signedInTl()
    expect(await api.listTrackableTeams()).toHaveLength(1)
    renderTable(api)

    fireEvent.mouseDown(await screen.findByRole('combobox', { name: 'Team' }))
    const options = await screen.findAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual([team.name])
  })

  it('shows one row per member for the week, blanks empty', async () => {
    const { api, week } = await signedInTl()
    renderTable(api)

    for (const row of week.rows) {
      for (const cell of await rowCells(row.name)) expect(cell).toHaveValue('')
    }
    expect(week.rows.length).toBeGreaterThan(1)
  })

  it('per-row Nothing to report fills that row only', async () => {
    const { api, week } = await signedInTl()
    renderTable(api)
    const [first, second] = week.rows

    fireEvent.click(await screen.findByRole('button', { name: `Nothing to report for ${first.name}` }))

    for (const cell of await rowCells(first.name)) expect(cell).toHaveValue('0')
    for (const cell of await rowCells(second.name)) expect(cell).toHaveValue('')
  })

  it('counts people who have entered numbers', async () => {
    const { api, team, week } = await signedInTl()
    const other = someoneElse(week)
    await api.saveTeamWeek(team.teamId, week.week.start, [
      { membershipId: other.membershipId, values: { [week.metrics[0].key]: 2 } },
    ])
    renderTable(api)

    expect(
      await screen.findByText(`1 of ${week.rows.length} people have entered numbers this week`),
    ).toBeInTheDocument()
  })

  it('saves changed rows only and shows the server refusal message', async () => {
    const { api, week } = await signedInTl()
    const other = someoneElse(week)
    const save = vi
      .spyOn(api, 'saveTeamWeek')
      .mockResolvedValue({ status: 'rejected', message: 'Not allowed for this person.', membershipId: other.membershipId })
    renderTable(api)
    const [cell] = await rowCells(other.name)

    fireEvent.change(cell, { target: { value: '5' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(save).toHaveBeenCalledOnce())
    expect(save.mock.calls[0][2]).toEqual([{ membershipId: other.membershipId, values: { [week.metrics[0].key]: 5 } }])
    expect(await screen.findByText('Not allowed for this person.')).toBeInTheDocument()
    const header = screen.getByRole('rowheader', { name: new RegExp(`^${other.name}`) })
    expect(header).toHaveTextContent('Not saved')
  })
})

describe('My team tab', () => {
  async function renderPage(persona: PersonaKey) {
    const api = createMockApi({ persona, latencyMs: 0 })
    await api.signIn()
    render(
      <MemoryRouter>
        <AppProviders api={api}>
          <TrackingPage />
        </AppProviders>
      </MemoryRouter>,
    )
  }

  it('shows for a team leader and opens the team table', async () => {
    await renderPage('tl')
    fireEvent.click(await screen.findByRole('tab', { name: 'My team' }))
    expect(await screen.findByRole('combobox', { name: 'Team' })).toBeInTheDocument()
  })

  it('is hidden from a member, who has no team to track', async () => {
    await renderPage('member')
    await screen.findAllByRole('textbox')
    // My tracking is their only tab, so there's no tab bar at all.
    expect(screen.queryByRole('tab', { name: 'My team' })).not.toBeInTheDocument()
  })
})
