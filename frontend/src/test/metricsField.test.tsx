/**
 * The Metrics field (docs/data-page.md, "Comparing metrics"): one or more metrics on a
 * chart, picked from one searchable, grouped list. Metrics that can't join say why.
 */
import { fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { ChartGroup, GvaGroup, GvaLine, GvaReport } from '../api/types'
import { MetricsField } from '../components/MetricsField'
import { type ChartPick, functionChoices } from '../lib/metricChoices'

const line = (metricKey: string, label: string, category: string, unit = 'count', functionKeys: string[] = []): GvaLine => ({
  metricKey, label, category, functionKeys, unit, aggregation: 'sum', lowerIsBetter: false,
  goal: null, actual: null, gva: null, gap: null,
})
const group = (functionKey: string, label: string, lines: GvaLine[], chartGroup: ChartGroup | null): GvaGroup => ({
  functionId: functionKey, functionKey, label, score: null, lines, homeMetricKey: null, chartGroup,
})
const CHOICES = functionChoices({
  productivity: [
    group('bnm', 'BnM', [line('accounts_engaged', 'Accounts Engaged', 'Social')], { key: 'marketing', joinsAny: true }),
    group('bd', 'BD', [line('bd_meeting', 'BD Meetings', 'Partners')], { key: 'partnerships', joinsAny: false }),
    group('ogv', 'oGV', [line('ec_sat', 'EC Sat', 'Outreach')], { key: 'exchange', joinsAny: false }),
  ],
  performance: [
    line('expa_ogv_applied', 'oGV Applications', 'Exchange', 'count', ['ogv']),
    line('expa_ogv_approved', 'oGV Approved', 'Exchange', 'count', ['ogv']),
    line('expa_ogv_pt_open_app', 'oGV Process Time Open→App', 'Process times', 'days', ['ogv']),
  ],
} as unknown as GvaReport)

const APL: ChartPick = { functionKey: 'ogv', metricKey: 'expa_ogv_applied' }

function Harness({ onChange = () => {}, onShowFunnel, focus = 'ogv' }: {
  onChange?: (picks: ChartPick[]) => void
  onShowFunnel?: () => void
  focus?: string | null
}) {
  const [picks, setPicks] = useState<ChartPick[]>([APL])
  return (
    <AppProviders api={createMockApi({ latencyMs: 0 })}>
      <MetricsField
        choices={CHOICES}
        focus={focus ?? undefined}
        value={picks}
        onChange={(next) => {
          setPicks(next)
          onChange(next)
        }}
        onShowFunnel={onShowFunnel}
      />
    </AppProviders>
  )
}

const field = () => screen.getByRole('combobox', { name: 'Metrics' })
const open = () => fireEvent.mouseDown(field())
const type = (text: string) => {
  fireEvent.focus(field())
  fireEvent.change(field(), { target: { value: text } })
}
const names = () => screen.queryAllByRole('option').map((o) => o.textContent)
/** The metrics on the chart, as their chips read. */
const chips = () => [...document.querySelectorAll('.MuiChip-label')].map((c) => c.textContent)

describe('MetricsField', () => {
  it('shows each charted metric as a chip, with its full name', () => {
    render(<Harness />)
    expect(chips()).toEqual(['oGV Applications'])
  })

  it("lists the focus function's metrics by category, then other functions by name", () => {
    render(<Harness />)
    open()
    const headings = screen.getAllByRole('group').map((g) => g.getAttribute('aria-labelledby') && document.getElementById(g.getAttribute('aria-labelledby')!)!.textContent)
    expect(headings).toEqual(['Outreach', 'Exchange', 'Process times', 'BnM', 'BD'])
    expect(within(screen.getByRole('group', { name: 'Exchange' })).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Applications',
      'Approved',
    ])
  })

  it('adds a metric', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    open()
    fireEvent.click(screen.getByRole('option', { name: /Accounts Engaged/ }))
    expect(onChange).toHaveBeenLastCalledWith([APL, { functionKey: 'bnm', metricKey: 'accounts_engaged' }])
    expect(chips()).toEqual(['oGV Applications', 'Accounts Engaged'])
  })

  it('greys out metrics that can’t join, and says why', () => {
    render(<Harness />)
    open()
    const meetings = screen.getByRole('option', { name: /BD Meetings/ })
    expect(meetings).toHaveAttribute('aria-disabled', 'true')
    expect(meetings).toHaveTextContent("Exchange and Partnerships can't be compared")
    expect(screen.getByRole('option', { name: /Open→App/ })).toHaveTextContent('Different unit (days)')
  })

  it('filters by name, abbreviation or function', () => {
    render(<Harness />)
    type('apd')
    expect(names()).toEqual(['Approved'])
    type('bnm')
    expect(names()).toEqual([expect.stringContaining('Accounts Engaged')])
    type('zzz')
    expect(screen.getByText('No metrics found')).toBeInTheDocument()
  })

  it('removes metrics with Backspace, the last one too (Tech Lead, 2026-12-31)', () => {
    const onChange = vi.fn()
    render(<Harness onChange={onChange} />)
    open()
    fireEvent.click(screen.getByRole('option', { name: /^Approved/ }))
    fireEvent.keyDown(field(), { key: 'Backspace' })
    expect(chips()).toEqual(['oGV Applications'])
    fireEvent.keyDown(field(), { key: 'Backspace' })
    expect(chips()).toEqual([])
    expect(onChange).toHaveBeenLastCalledWith([])
  })

  it('with nothing charted, every metric can be added', () => {
    render(<Harness />)
    fireEvent.keyDown(field(), { key: 'Backspace' })
    open()
    expect(screen.getByRole('option', { name: /BD Meetings/ })).not.toHaveAttribute('aria-disabled', 'true')
  })

  it('offers the whole funnel when there is one', () => {
    const onShowFunnel = vi.fn()
    render(<Harness onShowFunnel={onShowFunnel} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show the whole funnel' }))
    expect(onShowFunnel).toHaveBeenCalled()
  })

  it('without a focus function, lists every function by name', () => {
    render(<Harness focus={null} />)
    open()
    expect(screen.getByRole('group', { name: 'oGV' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show the whole funnel' })).not.toBeInTheDocument()
  })
})
