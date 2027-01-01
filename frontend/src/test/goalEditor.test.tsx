/**
 * Set goals (MVP section 11, step 3.5): goals by month for a function, a team or a
 * person. Rendered with the mock API; rows the mock can't produce (averaged metrics,
 * metrics owned by another function) are made by wrapping `getGoals`.
 */
import dayjs from 'dayjs'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { PersonaKey } from '../api/mock/seed'
import type { Api, GoalMetric } from '../api/types'
import { GoalEditor } from '../components/tracking/GoalEditor'
import { formatGoal, openingMonth } from '../lib/tracking'
import { mondaysOf, weekLabel } from '../lib/weeks'
import { TrackingPage } from '../pages/TrackingPage'

const today = () => dayjs().format('YYYY-MM-DD')

async function signedIn(persona: PersonaKey) {
  const api = createMockApi({ persona, latencyMs: 0 })
  await api.signIn()
  return api
}

/** Changes the sheet's metrics, e.g. to make one averaged or owned elsewhere. */
function withMetrics(api: Api, change: (metrics: GoalMetric[]) => GoalMetric[]): Api {
  return {
    ...api,
    getGoals: async (...args) => {
      const sheet = await api.getGoals(...args)
      return { ...sheet, metrics: change(sheet.metrics) }
    },
  }
}

function render_(api: Api, ui = <GoalEditor />) {
  render(
    <MemoryRouter>
      <AppProviders api={api}>{ui}</AppProviders>
    </MemoryRouter>,
  )
}

/** The cells of one metric's row. */
async function rowCells(metricLabel: string) {
  const header = await screen.findByRole('rowheader', { name: new RegExp(`^${metricLabel}`) })
  return within(header.closest('tr')!).getAllByRole('textbox')
}

beforeEach(() => sessionStorage.clear())

describe('GoalEditor', () => {
  it('shows Set goals only with a kpi_goal or function_goal grant', async () => {
    render_(await signedIn('lcvp'), <TrackingPage />)
    expect(await screen.findByRole('tab', { name: 'Set goals' })).toBeInTheDocument()
  })

  it('hides Set goals from a member', async () => {
    render_(await signedIn('member'), <TrackingPage />)
    await screen.findAllByRole('textbox')
    expect(screen.queryByRole('tab', { name: 'Set goals' })).not.toBeInTheDocument()
  })

  it('Per week sets goals for specific weeks of one month, any kind of metric', async () => {
    const base = await signedIn('lcvp')
    const api = withMetrics(base, (metrics) =>
      metrics.map((m, i) => (i === 1 ? { ...m, aggregation: 'average' as const } : m)),
    )
    const save = vi.spyOn(api, 'saveGoals')
    render_(api)
    const target = { level: 'function' as const, ...(await api.getGoalTargets()).functions[0] }
    const sheet = await api.getGoals(target)
    const [sumMetric, averageMetric] = sheet.metrics
    const [firstMonday] = mondaysOf(openingMonth(sheet.months, today()))

    fireEvent.click(await screen.findByRole('button', { name: 'Per week' }))
    expect(await screen.findByRole('columnheader', { name: weekLabel(firstMonday) })).toBeInTheDocument()
    fireEvent.change((await rowCells(sumMetric.label))[0], { target: { value: '10' } })
    fireEvent.change((await rowCells(averageMetric.label))[0], { target: { value: '5' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(save).toHaveBeenCalledOnce())
    expect(save.mock.calls[0][1]).toEqual([])
    expect(save.mock.calls[0][2]).toEqual([
      { metric: sumMetric.key, week: firstMonday, value: 10 },
      { metric: averageMetric.key, week: firstMonday, value: 5 },
    ])
  })

  it("an empty week shows the month's goal as a hint; a saved week goal shows in its box", async () => {
    const api = await signedIn('lcvp')
    const target = { level: 'function' as const, ...(await api.getGoalTargets()).functions[0] }
    const sheet = await api.getGoals(target)
    const month = openingMonth(sheet.months, today())
    const [first, second] = mondaysOf(month)
    const metric = sheet.metrics[0]
    await api.saveGoals(target, [{ metric: metric.key, month, value: 10, per: 'month' }], [
      { metric: metric.key, week: second, value: 4 },
    ])
    const save = vi.spyOn(api, 'saveGoals')
    render_(api)

    fireEvent.click(await screen.findByRole('button', { name: 'Per week' }))
    await screen.findByRole('columnheader', { name: weekLabel(first) })
    const [firstBox, secondBox] = await rowCells(metric.label)
    // 10 a month, spread over its days: shown greyed, not saved for the week.
    expect(firstBox).toHaveValue('')
    expect(firstBox).toHaveAttribute('placeholder', String(formatGoal((10 * 7) / dayjs(month).daysInMonth())))
    expect(secondBox).toHaveValue('4')

    // Emptying a week's own goal sends null: that week goes back to the month's.
    fireEvent.change(secondBox, { target: { value: '' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(save).toHaveBeenCalledOnce())
    expect(save.mock.calls[0][2]).toEqual([{ metric: metric.key, week: second, value: null }])
  })

  it('‹ › move Per week one month at a time', async () => {
    const api = await signedIn('lcvp')
    render_(api)
    const target = { level: 'function' as const, ...(await api.getGoalTargets()).functions[0] }
    const { months } = await api.getGoals(target)
    const opening = openingMonth(months, today())
    const atEnd = opening === months.at(-1)
    const other = months[months.indexOf(opening) + (atEnd ? -1 : 1)]

    fireEvent.click(await screen.findByRole('button', { name: 'Per week' }))
    await screen.findByRole('columnheader', { name: weekLabel(mondaysOf(opening)[0]) })
    fireEvent.click(screen.getByRole('button', { name: atEnd ? 'Previous month' : 'Next month' }))
    expect(await screen.findByRole('columnheader', { name: weekLabel(mondaysOf(other)[0]) })).toBeInTheDocument()
  })

  it('shows no metric headings', async () => {
    const base = await signedIn('lcvp')
    const api = withMetrics(base, (metrics) =>
      metrics.map((m, i) => ({ ...m, category: i === 0 ? 'Social' : 'Events' })),
    )
    render_(api)
    await screen.findAllByRole('textbox')
    // Headings help in the weekly grid; in Set goals they add nothing (Tech Lead, 2026-12-29).
    expect(screen.queryAllByText(/^(Events|Social)$/, { selector: 'th' })).toEqual([])
    expect(screen.getByRole('table')).toHaveClass('MuiTable-stickyHeader')
  })

  it('owned-elsewhere metric is read only with the owner named', async () => {
    const base = await signedIn('lcvp')
    const api = withMetrics(base, (metrics) =>
      metrics.map((m, i) => (i === 0 ? { ...m, owned: false, ownerLabel: 'oGTa' } : m)),
    )
    render_(api)
    const [owned] = (await api.getGoals({ level: 'function', ...(await api.getGoalTargets()).functions[0] })).metrics

    // Shown as plain text, not boxes: nothing to type into.
    const header = await screen.findByRole('rowheader', { name: new RegExp(`^${owned.label}`) })
    expect(within(header.closest('tr')!).queryAllByRole('textbox')).toEqual([])
    expect(screen.getByText('Owned by oGTa')).toBeInTheDocument()
  })

  it('a 0 saves as no goal, shown as a dash', async () => {
    const api = await signedIn('lcvp')
    const save = vi.spyOn(api, 'saveGoals')
    render_(api)
    const target = { level: 'function' as const, ...(await api.getGoalTargets()).functions[0] }
    const [metric] = (await api.getGoals(target)).metrics

    const [cell] = await rowCells(metric.label)
    fireEvent.change(cell, { target: { value: '12' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    await waitFor(async () => expect((await rowCells(metric.label))[0]).toHaveValue('12'))

    fireEvent.change((await rowCells(metric.label))[0], { target: { value: '0' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2))

    await waitFor(async () => expect((await rowCells(metric.label))[0]).toHaveValue(''))
    expect((await rowCells(metric.label))[0]).toHaveAttribute('placeholder', '–')
    expect(screen.getByRole('list', { name: 'What the symbols mean' })).toHaveTextContent('no goal')
  })

  it('says so when the server refuses a goal sheet, instead of loading forever', async () => {
    const base = await signedIn('lcvp')
    const api: Api = { ...base, getGoals: async () => Promise.reject(new Error('404')) }
    render_(api)
    expect(await screen.findByText("You can't see or set goals for this.")).toBeInTheDocument()
    expect(screen.queryByLabelText('Loading goals')).not.toBeInTheDocument()
  })
})
