/**
 * MonthPicker (Home, step 7): ‹ [December 2026 ▾] › with a year-and-month grid in a
 * popover. Dates are ISO, always the 1st of the month.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { IsoDate } from '../api/types'
import { MonthPicker } from '../components/MonthPicker'

const MIN = '2025-01-01'
const MAX = '2026-12-01'

function Harness({ start, onChange = () => {}, empty = [] }: { start: IsoDate; onChange?: (m: IsoDate) => void; empty?: IsoDate[] }) {
  const [month, setMonth] = useState(start)
  return (
    <MonthPicker
      value={month}
      onChange={(m) => {
        setMonth(m)
        onChange(m)
      }}
      min={MIN}
      max={MAX}
      emptyMonths={empty}
      headingId="picker-title"
    />
  )
}

function show(start: IsoDate, props: Partial<Parameters<typeof Harness>[0]> = {}) {
  render(
    <AppProviders api={createMockApi({ latencyMs: 0 })}>
      <Harness start={start} {...props} />
    </AppProviders>,
  )
}

const label = (name: string) => screen.getByRole('button', { name })
const open = (name: string) => fireEvent.click(label(name))
const grid = () => screen.getByRole('dialog', { name: 'Choose a month' })

describe('MonthPicker', () => {
  it('shows the month as a heading, with a button that opens the grid', () => {
    show('2026-12-01')
    expect(screen.getByRole('heading', { name: 'December 2026' })).toBeInTheDocument()
    open('December 2026')
    expect(within(grid()).getByText('2026')).toBeInTheDocument()
    expect(within(grid()).getByRole('button', { name: 'Dec 2026' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('puts both arrows before the label, and names the label with the shown month only', () => {
    show('2026-05-01')
    const prev = label('Previous month')
    const next = label('Next month')
    const month = label('May 2026')
    // DOCUMENT_POSITION_FOLLOWING: the second node comes after the first.
    expect(prev.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(next.compareDocumentPosition(month) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // The other months reserve the width but are hidden from the button's name.
    expect(screen.getByRole('heading', { name: 'May 2026' })).toBeInTheDocument()
    expect(within(month).getByText('September 2026')).toHaveAttribute('aria-hidden', 'true')
  })

  it('the arrows move one month, and stop at the latest month', () => {
    show('2026-11-01')
    fireEvent.click(label('Next month'))
    expect(screen.getByRole('heading', { name: 'December 2026' })).toBeInTheDocument()
    expect(label('Next month')).toBeDisabled()
    expect(label('Previous month')).toBeEnabled()
  })

  it('the arrows stop at the earliest month', () => {
    show('2025-02-01')
    fireEvent.click(label('Previous month'))
    expect(screen.getByRole('heading', { name: 'January 2025' })).toBeInTheDocument()
    expect(label('Previous month')).toBeDisabled()
  })

  it('months before the earliest are disabled in the grid, and so are the year arrows', () => {
    render(
      <AppProviders api={createMockApi({ latencyMs: 0 })}>
        <MonthPicker value="2026-12-01" onChange={() => {}} min="2025-03-01" max={MAX} headingId="t" />
      </AppProviders>,
    )
    open('December 2026')
    expect(within(grid()).getByRole('button', { name: 'Next year' })).toBeDisabled()
    fireEvent.click(within(grid()).getByRole('button', { name: 'Previous year' }))
    expect(within(grid()).getByText('2025')).toBeInTheDocument()
    expect(within(grid()).getByRole('button', { name: 'Feb 2025' })).toBeDisabled()
    expect(within(grid()).getByRole('button', { name: 'Mar 2025' })).toBeEnabled()
    expect(within(grid()).getByRole('button', { name: 'Previous year' })).toBeDisabled()
  })

  it('a month after the latest one is disabled', () => {
    render(
      <AppProviders api={createMockApi({ latencyMs: 0 })}>
        <MonthPicker value="2026-11-01" onChange={() => {}} min={MIN} max="2026-11-01" headingId="t" />
      </AppProviders>,
    )
    open('November 2026')
    expect(within(grid()).getByRole('button', { name: 'Dec 2026' })).toBeDisabled()
  })

  it('rolls over from December to January', () => {
    const onChange = vi.fn()
    render(
      <AppProviders api={createMockApi({ latencyMs: 0 })}>
        <MonthPicker value="2026-12-01" onChange={onChange} min={MIN} max="2027-03-01" headingId="t" />
      </AppProviders>,
    )
    fireEvent.click(label('Next month'))
    expect(onChange).toHaveBeenCalledWith('2027-01-01')
  })

  it('rolls back from January to December', () => {
    const onChange = vi.fn()
    show('2026-01-01', { onChange })
    fireEvent.click(label('Previous month'))
    expect(onChange).toHaveBeenCalledWith('2025-12-01')
  })

  it('changing the year changes only the grid, not the selected month', async () => {
    const onChange = vi.fn()
    show('2026-12-01', { onChange })
    open('December 2026')
    fireEvent.click(within(grid()).getByRole('button', { name: 'Previous year' }))
    expect(within(grid()).getByText('2025')).toBeInTheDocument()
    expect(within(grid()).getByRole('button', { name: 'Dec 2025' })).toHaveAttribute('aria-pressed', 'false')
    fireEvent.keyDown(grid(), { key: 'Escape' })
    expect(onChange).not.toHaveBeenCalled()
    expect(await screen.findByRole('heading', { name: 'December 2026' })).toBeInTheDocument()
  })

  it('picking a month selects it and closes the grid', () => {
    show('2026-12-01')
    open('December 2026')
    fireEvent.click(within(grid()).getByRole('button', { name: 'Mar 2026' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'March 2026' })).toBeInTheDocument()
  })

  it('"This month" picks the latest month and closes the grid', () => {
    show('2025-06-01')
    open('June 2025')
    fireEvent.click(within(grid()).getByRole('button', { name: 'This month' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'December 2026' })).toBeInTheDocument()
  })

  it('Escape closes the grid and puts focus back on the label', async () => {
    show('2026-12-01')
    label('December 2026').focus()
    open('December 2026')
    fireEvent.keyDown(grid(), { key: 'Escape' })
    expect(await screen.findByRole('button', { name: 'December 2026' })).toHaveFocus()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('a month with no data is greyed but can still be picked', () => {
    show('2026-12-01', { empty: ['2026-10-01'] })
    open('December 2026')
    const october = within(grid()).getByRole('button', { name: 'Oct 2026 (no data)' })
    expect(october).toBeEnabled()
    fireEvent.click(october)
    expect(screen.getByRole('heading', { name: 'October 2026' })).toBeInTheDocument()
  })
})
