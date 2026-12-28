/**
 * The scorecard grid (MVP step 3.2/3.3): metrics as rows, Monday-to-Sunday weeks as
 * columns. Rendered with the mock API, which follows the backend's rules.
 *
 * Decisions pinned here (docs/design/tracking-and-goals.md):
 * - an empty box means "not reported" (shown as a dash), never 0;
 * - "Nothing to report" fills only the empty cells of one week with 0;
 * - only changed cells are sent; clearing a cell sends null;
 * - weeks you can't change show their numbers as plain text and say why;
 * - whole numbers only (Tech Lead, 2026-12-29);
 * - ‹ › move one week; arrow keys and Enter move between boxes;
 * - unsaved changes are never lost without asking.
 */
import dayjs from 'dayjs'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { PersonaKey } from '../api/mock/seed'
import type { Api, Me, TrackingGrid, TrackingMetric } from '../api/types'
import { ScorecardGrid } from '../components/tracking/ScorecardGrid'
import { parseCellInput } from '../lib/cellInput'
import { formatGoal, groupMetrics, trackingOrder } from '../lib/tracking'
import { shiftWeeks, weekOf } from '../lib/weeks'
import { TrackingPage } from '../pages/TrackingPage'

const COUNT: Pick<TrackingMetric, 'min' | 'max'> = { min: 0, max: null }
const NPS: Pick<TrackingMetric, 'min' | 'max'> = { min: -100, max: 100 }
const THIS_MONDAY = weekOf(dayjs().format('YYYY-MM-DD'))

async function signedIn(persona: PersonaKey) {
  const api = createMockApi({ persona, latencyMs: 0 })
  await api.signIn()
  const me = (await api.getMe()) as Me
  return { api, me, membershipId: me.memberships[0].id }
}

function renderGrid(api: Api, membershipId: string) {
  render(
    <MemoryRouter>
      <AppProviders api={api}>
        <ScorecardGrid membershipId={membershipId} label="Your numbers" />
      </AppProviders>
    </MemoryRouter>,
  )
}

/** Every number box of one week, in metric order. */
async function weekCells(weekLabel: string) {
  await screen.findAllByRole('textbox')
  return screen.getAllByRole('textbox').filter((el) => el.getAttribute('aria-label')?.endsWith(`week ${weekLabel}`))
}

/** The labels of the weeks shown, oldest first. */
async function weekLabels(api: Api, membershipId: string) {
  const grid = await api.getTrackingGrid(membershipId)
  return grid.weeks.map((w) => w.label)
}

/** The metric in the top row: the first of the first heading (groupMetrics). */
const firstShown = (grid: TrackingGrid) => groupMetrics(grid.metrics)[0].metrics[0].key

const lastWeekLabel = async (api: Api, membershipId: string) => (await weekLabels(api, membershipId)).at(-1)!

beforeEach(() => sessionStorage.clear())

describe('parseCellInput', () => {
  it('accepts whole numbers only', () => {
    for (const bad of ['1,5', '1e3', 'abc', '2.5', '2.']) {
      expect(parseCellInput(bad, COUNT)).toEqual({ ok: false, error: 'Enter a whole number, like 3' })
    }
    expect(parseCellInput('', COUNT)).toEqual({ ok: true, value: null })
    expect(parseCellInput(' 0 ', COUNT)).toEqual({ ok: true, value: 0 })
    expect(parseCellInput('12', COUNT)).toEqual({ ok: true, value: 12 })
  })

  it('refuses -3 for a count metric and accepts -30 for an NPS metric', () => {
    expect(parseCellInput('-3', COUNT)).toEqual({ ok: false, error: 'Enter a number of 0 or more' })
    expect(parseCellInput('-30', NPS)).toEqual({ ok: true, value: -30 })
    expect(parseCellInput('101', NPS)).toEqual({ ok: false, error: 'Enter a number from -100 to 100' })
  })
})

describe('formatGoal', () => {
  it('rounds to a whole number, or one decimal below 10', () => {
    expect(formatGoal(2.333)).toBe(2.3)
    expect(formatGoal(0.5)).toBe(0.5)
    expect(formatGoal(9.96)).toBe(10)
    expect(formatGoal(12.4)).toBe(12)
    expect(formatGoal(44.6)).toBe(45)
    expect(formatGoal(-4.26)).toBe(-4.3)
  })
})

describe('groupMetrics', () => {
  const m = (key: string, category: string | null) => ({ key, category })

  it('groups by heading, A to Z, with metrics that have none last under "Other"', () => {
    const groups = groupMetrics([m('a', 'Social'), m('b', null), m('c', 'Events'), m('d', 'Social')])
    expect(groups.map((g) => [g.heading, g.metrics.map((x) => x.key)])).toEqual([
      ['Events', ['c']],
      ['Social', ['a', 'd']],
      ['Other', ['b']],
    ])
  })

  it('shows no heading when every metric is in the same group', () => {
    expect(groupMetrics([m('a', 'Outreach'), m('b', 'Outreach')]).map((g) => g.heading)).toEqual([null])
    expect(groupMetrics([m('a', null)]).map((g) => g.heading)).toEqual([null])
  })
})

describe('trackingOrder', () => {
  it('puts the primary membership first', () => {
    const a = { id: 'a', isPrimary: false }
    const b = { id: 'b', isPrimary: true }
    expect(trackingOrder([a, b]).map((m) => m.id)).toEqual(['b', 'a'])
  })
})

describe('ScorecardGrid', () => {
  it('shows an empty box with a dash, not 0', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    const cells = await weekCells(await lastWeekLabel(api, membershipId))
    expect(cells.length).toBeGreaterThan(0)
    for (const cell of cells) {
      expect(cell).toHaveValue('')
      expect(cell).toHaveAttribute('placeholder', '–')
    }
  })

  it('opens on this week and marks it', async () => {
    const { api, membershipId } = await signedIn('member')
    const load = vi.spyOn(api, 'getTrackingGrid')
    renderGrid(api, membershipId)
    await screen.findAllByRole('textbox')
    expect(load).toHaveBeenCalledWith(membershipId, undefined, 6)
    expect(screen.getByRole('columnheader', { name: /This week/ })).toBeInTheDocument()
  })

  it('Nothing to report fills only the empty cells of that week with 0, and stays pressed', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    const label = await lastWeekLabel(api, membershipId)
    const [first, ...rest] = await weekCells(label)
    fireEvent.change(first, { target: { value: '5' } })

    const button = screen.getByRole('button', { name: `Nothing to report for ${label}` })
    expect(button).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(button)

    expect(first).toHaveValue('5')
    for (const cell of rest) expect(cell).toHaveValue('0')
    expect(button).toHaveAttribute('aria-pressed', 'true')
  })

  it('names each Nothing to report button by its week', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    await screen.findAllByRole('textbox')
    const buttons = screen.getAllByRole('button', { name: /^Nothing to report for / })
    expect(new Set(buttons.map((b) => b.getAttribute('aria-label'))).size).toBe(buttons.length)
  })

  it('says Unsaved changes, saves only changed cells, then confirms', async () => {
    const { api, membershipId } = await signedIn('member')
    const save = vi.spyOn(api, 'saveTracking')
    renderGrid(api, membershipId)
    const grid = await api.getTrackingGrid(membershipId)
    const week = grid.weeks[grid.weeks.length - 1]
    const [first] = await weekCells(week.label)
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

    fireEvent.change(first, { target: { value: '4' } })
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(save).toHaveBeenCalledOnce())
    expect(save.mock.calls[0][1]).toEqual([{ week: week.start, metric: firstShown(grid), value: 4 }])
    expect(await screen.findByRole('status')).toHaveTextContent('Saved.')
    expect(screen.queryByText('Unsaved changes')).not.toBeInTheDocument()
  })

  it('clearing a value sends null', async () => {
    const { api, membershipId } = await signedIn('member')
    const grid = await api.getTrackingGrid(membershipId)
    const week = grid.weeks[grid.weeks.length - 1]
    await api.saveTracking(membershipId, [{ week: week.start, metric: firstShown(grid), value: 3 }])
    const save = vi.spyOn(api, 'saveTracking')
    renderGrid(api, membershipId)
    const [first] = await weekCells(week.label)
    await waitFor(() => expect(first).toHaveValue('3'))

    fireEvent.change(first, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(save).toHaveBeenCalledOnce())
    expect(save.mock.calls[0][1]).toEqual([{ week: week.start, metric: firstShown(grid), value: null }])
  })

  it('‹ › move one week at a time, and This week jumps back', async () => {
    const { api, membershipId } = await signedIn('member')
    const load = vi.spyOn(api, 'getTrackingGrid')
    renderGrid(api, membershipId)
    await screen.findAllByRole('textbox')

    fireEvent.click(screen.getByRole('button', { name: 'Previous week' }))
    await waitFor(() => expect(load).toHaveBeenLastCalledWith(membershipId, shiftWeeks(THIS_MONDAY, -1), 6))

    await waitFor(() => expect(screen.getByRole('button', { name: 'This week' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'This week' }))
    await waitFor(() => expect(load).toHaveBeenLastCalledWith(membershipId, THIS_MONDAY, 6))
  })

  it('shows a week you cannot change as plain text with a lock, not as boxes', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    await screen.findAllByRole('textbox')
    // Two weeks ahead hasn't started yet.
    fireEvent.click(screen.getByRole('button', { name: 'Next week' }))
    fireEvent.click(screen.getByRole('button', { name: 'Next week' }))
    const future = (await api.getTrackingGrid(membershipId, shiftWeeks(THIS_MONDAY, 2), 1)).weeks[0].label

    await waitFor(() => expect(screen.getAllByText('Locked').length).toBeGreaterThan(0))
    expect(screen.getAllByRole('textbox').filter((el) => el.getAttribute('aria-label')?.endsWith(future))).toEqual([])
    expect(screen.getAllByText("This week hasn't started yet.").length).toBeGreaterThan(0)
  })

  it("tells a new member their pre-join weeks are outside the membership, not 'closed'", async () => {
    const { api, membershipId } = await signedIn('member')
    const preJoin: Api = {
      ...api,
      getTrackingGrid: async (...args) => {
        const real = await api.getTrackingGrid(...args)
        return {
          ...real,
          weeks: real.weeks.map((w, i) => (i === 0 ? { ...w, editable: false, lockReason: 'outside_membership' as const } : w)),
        }
      },
    }
    renderGrid(preJoin, membershipId)
    await screen.findAllByRole('textbox')

    expect(screen.getByText("This week is outside this membership's dates.")).toBeInTheDocument()
    expect(screen.queryByText(/closed for changes/)).not.toBeInTheDocument()
  })

  it('blocks Save while a cell is invalid and marks it', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    const [first] = await weekCells(await lastWeekLabel(api, membershipId))

    fireEvent.change(first, { target: { value: '2.5' } })

    expect(first).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Enter a whole number, like 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })

  it('arrow keys and Enter move between boxes', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    const labels = await weekLabels(api, membershipId)
    const [thisWeekFirst, thisWeekSecond] = await weekCells(labels.at(-1)!)
    const [lastWeekFirst] = await weekCells(labels.at(-2)!)

    thisWeekFirst.focus()
    fireEvent.keyDown(thisWeekFirst, { key: 'ArrowDown' })
    expect(thisWeekSecond).toHaveFocus()

    fireEvent.keyDown(thisWeekSecond, { key: 'ArrowUp' })
    expect(thisWeekFirst).toHaveFocus()

    fireEvent.keyDown(thisWeekFirst, { key: 'ArrowLeft' })
    expect(lastWeekFirst).toHaveFocus()

    fireEvent.keyDown(lastWeekFirst, { key: 'Enter' })
    expect((await weekCells(labels.at(-2)!))[1]).toHaveFocus()
  })

  it('explains the dash and the people icon in a legend', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    await screen.findAllByRole('textbox')
    const legend = screen.getByRole('list', { name: 'What the symbols mean' })
    expect(legend).toHaveTextContent('not reported')
    expect(legend).toHaveTextContent('Entered by your team leader')
  })

  it('asks before discarding unsaved changes on Previous week', async () => {
    const { api, membershipId } = await signedIn('member')
    renderGrid(api, membershipId)
    const [first] = await weekCells(await lastWeekLabel(api, membershipId))
    fireEvent.change(first, { target: { value: '2' } })

    fireEvent.click(screen.getByRole('button', { name: 'Previous week' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(first).toHaveValue('2')
  })

  it('shows a message instead of an empty grid when there is nothing to track', async () => {
    const { api, membershipId } = await signedIn('lcp')
    const empty: Api = {
      ...api,
      getTrackingGrid: async (...args) => ({ ...(await api.getTrackingGrid(...args)), metrics: [] }),
    }
    renderGrid(empty, membershipId)
    expect(await screen.findByText(/There's nothing for you to track here/)).toBeInTheDocument()
  })
})

describe('TrackingPage', () => {
  function renderPage(api: Api) {
    render(
      <MemoryRouter>
        <AppProviders api={api}>
          <TrackingPage />
        </AppProviders>
      </MemoryRouter>,
    )
  }

  it('hides the tab bar when My tracking is the only tab', async () => {
    const { api } = await signedIn('member')
    renderPage(api)
    await screen.findAllByRole('textbox')
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument()
  })

  it('switches between two memberships with the function switcher', async () => {
    const { api } = await signedIn('dualTl')
    const mine = await api.listMyTrackingMemberships()
    const load = vi.spyOn(api, 'getTrackingGrid')
    renderPage(api)
    const switcher = await screen.findByRole('group', { name: 'Your functions' })
    const buttons = within(switcher).getAllByRole('button')
    expect(buttons).toHaveLength(2)

    expect(buttons[0]).toHaveAttribute('aria-pressed', 'true')
    await waitFor(() => expect(load).toHaveBeenCalledWith(mine[0].id, undefined, 6))

    fireEvent.click(buttons[1])

    await waitFor(() => expect(load).toHaveBeenCalledWith(mine[1].id, undefined, 6))
  })

  it('offers a just-ended membership as its own entry, e.g. after a renewal', async () => {
    const { api } = await signedIn('member')
    const [current] = await api.listMyTrackingMemberships()
    const renewed: Api = {
      ...api,
      listMyTrackingMemberships: async () => [
        current,
        { ...current, id: 'm-old', startDate: '2026-06-01', endDate: '2026-11-30', isPrimary: false, ended: true },
      ],
    }
    renderPage(renewed)
    const switcher = await screen.findByRole('group', { name: 'Your functions' })
    expect(within(switcher).getByRole('button', { name: /ended 30 Nov/ })).toBeInTheDocument()
  })

  it('asks before discarding unsaved changes on tab change', async () => {
    const { api, membershipId } = await signedIn('lcvp')
    renderPage(api)
    const [first] = await weekCells(await lastWeekLabel(api, membershipId))
    fireEvent.change(first, { target: { value: '7' } })

    fireEvent.click(screen.getByRole('tab', { name: 'Track someone' }))
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Discard changes' }))

    expect(await screen.findByLabelText('Search people you can track')).toBeInTheDocument()
  })

  it('Track someone lists everyone you can track, ten to a page, with the search on top', async () => {
    const { api } = await signedIn('lcvp')
    renderPage(api)
    fireEvent.click(await screen.findByRole('tab', { name: 'Track someone' }))
    const results = await screen.findByRole('list', { name: 'Search results' })
    expect(within(results).getAllByRole('button')).toHaveLength(10)
    const firstPage = within(results).getAllByRole('button')[0].textContent

    fireEvent.click(screen.getByRole('button', { name: 'Go to page 2' }))
    await waitFor(() =>
      expect(within(screen.getByRole('list', { name: 'Search results' })).getAllByRole('button')[0].textContent).not.toBe(
        firstPage,
      ),
    )
  })

  it('Track someone opens the same grid for the picked person', async () => {
    const { api } = await signedIn('lcvp')
    renderPage(api)
    fireEvent.click(await screen.findByRole('tab', { name: 'Track someone' }))
    const results = await screen.findByRole('list', { name: 'Search results' })
    fireEvent.click(within(results).getAllByRole('button')[0])

    expect(await screen.findByRole('region', { name: /'s numbers$/ })).toBeInTheDocument()
  })
})

describe('ScorecardGrid polish', () => {
  const metric = (key: string, label: string, category: string | null): TrackingMetric => ({
    key,
    label,
    unit: 'count',
    description: null,
    aggregation: 'sum',
    min: 0,
    max: null,
    category,
  })

  /** Renders the grid with these metrics and weekly goals in place of the mock's. */
  async function stubbed(changes: (grid: TrackingGrid) => Partial<TrackingGrid>) {
    const { api, membershipId } = await signedIn('member')
    const real = await api.getTrackingGrid(membershipId, undefined, 6)
    vi.spyOn(api, 'getTrackingGrid').mockResolvedValue({ ...real, cells: [], ...changes(real) })
    renderGrid(api, membershipId)
    await screen.findAllByRole('textbox')
    return real.weeks.at(-1)!
  }

  const rowOf = (label: string) => screen.getByRole('rowheader', { name: label }).closest('tr')!

  it('groups metrics under headings', async () => {
    await stubbed(() => ({
      metrics: [metric('a', 'Contacts', 'Outreach'), metric('b', 'Sign ups', 'Events'), metric('c', 'Misc', null)],
    }))
    const headings = screen.getAllByText(/^(Events|Outreach|Other)$/, { selector: 'th' }).map((el) => el.textContent)
    expect(headings).toEqual(['Events', 'Outreach', 'Other'])
  })

  it('shows weekly goals rounded, and marks a number that meets its goal', async () => {
    const week = await stubbed((grid) => ({
      metrics: [metric('a', 'Contacts', null), metric('b', 'Sign ups', null)],
      weeklyGoals: [
        { metric: 'a', week: grid.weeks.at(-1)!.start, value: 2.333 },
        { metric: 'b', week: grid.weeks.at(-1)!.start, value: 12.4 },
      ],
    }))
    expect(within(rowOf('Contacts')).getByText('2.3')).toBeInTheDocument()
    expect(within(rowOf('Sign ups')).getByText('12')).toBeInTheDocument()

    const box = screen.getByRole('textbox', { name: `Contacts, week ${week.label}` })
    fireEvent.change(box, { target: { value: '2' } })
    expect(box).not.toHaveAccessibleDescription(/meets the weekly goal/i)
    fireEvent.change(box, { target: { value: '3' } })
    expect(box).toHaveAccessibleDescription(/meets the weekly goal/i)
  })

  it('gives empty boxes the light edge until something is typed', async () => {
    const week = await stubbed(() => ({ metrics: [metric('a', 'Contacts', null)] }))
    const box = screen.getByRole('textbox', { name: `Contacts, week ${week.label}` })
    expect(box.closest('.MuiOutlinedInput-root')).toHaveClass('cell-empty')
    fireEvent.change(box, { target: { value: '4' } })
    expect(box.closest('.MuiOutlinedInput-root')).not.toHaveClass('cell-empty')
  })

  it('marks this week with plain text and keeps Nothing to report looking clickable', async () => {
    await stubbed(() => ({ metrics: [metric('a', 'Contacts', null)] }))
    const header = screen.getByRole('columnheader', { name: /This week/ })
    expect(header.querySelector('.MuiChip-root')).toBeNull()
    for (const button of screen.getAllByRole('button', { name: /^Nothing to report/ })) {
      expect(button).toHaveClass('MuiButton-outlined', 'MuiButton-colorPrimary')
      expect(button).toBeEnabled()
    }
  })

  it('keeps the week headers in view while scrolling', async () => {
    await stubbed(() => ({ metrics: [metric('a', 'Contacts', null)] }))
    expect(screen.getByRole('table')).toHaveClass('MuiTable-stickyHeader')
  })
})
