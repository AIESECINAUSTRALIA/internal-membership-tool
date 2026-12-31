/**
 * Home's metric picker (docs/home-page.md): a Function field, then the Metrics field.
 * The list's details (grouping, search, reasons) are tested in metricsField.test.tsx.
 */
import { fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { GvaLine, GvaReport } from '../api/types'
import { MetricPicker } from '../components/home/MetricPicker'
import { type ChartPick, type FunctionChoice, functionChoices } from '../lib/metricChoices'

const line = (metricKey: string, label: string, category: string, functionKeys: string[] = []): GvaLine => ({
  metricKey, label, category, functionKeys, unit: 'count', aggregation: 'sum', lowerIsBetter: false,
  goal: null, actual: null, gva: null, gap: null,
})
const CHOICES = functionChoices({
  productivity: [
    { functionId: '1', functionKey: 'bnm', label: 'BnM', score: null, homeMetricKey: null, chartGroup: null, lines: [line('posts_created', 'Posts Created', 'Social')] },
    { functionId: '2', functionKey: 'ogv', label: 'oGV', score: null, homeMetricKey: 'ec_sat', chartGroup: null, lines: [line('ec_sat', 'EC Sat', 'Outreach')] },
  ],
  performance: [line('expa_ogv_applied', 'oGV Applications', 'Exchange', ['ogv', 'bnm'])],
} as unknown as GvaReport)

/** Holds the picker's state the way Home does: a new function starts on its first metric. */
function Harness({ choices = CHOICES }: { choices?: FunctionChoice[] }) {
  const [functionKey, setFunctionKey] = useState('ogv')
  const [picks, setPicks] = useState<ChartPick[]>([{ functionKey: 'ogv', metricKey: 'expa_ogv_applied' }])
  return (
    <AppProviders api={createMockApi({ latencyMs: 0 })}>
      <MetricPicker
        choices={choices}
        functionKey={functionKey}
        picks={picks}
        onFunctionChange={(key) => {
          setFunctionKey(key)
          const first = choices.find((c) => c.functionKey === key)!.metrics[0]
          setPicks([{ functionKey: key, metricKey: first.line.metricKey }])
        }}
        onPicksChange={setPicks}
      />
    </AppProviders>
  )
}

const chips = () => [...document.querySelectorAll('.MuiChip-label')].map((c) => c.textContent)

describe('MetricPicker', () => {
  it('picking a function starts its chart again', () => {
    render(<Harness />)
    expect(chips()).toEqual(['oGV Applications'])
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Function' }))
    fireEvent.click(screen.getByRole('option', { name: 'BnM' }))
    expect(chips()).toEqual(['Posts Created'])
  })

  it('hides the Function field when there is only one function', () => {
    render(<Harness choices={CHOICES.filter((c) => c.functionKey === 'ogv')} />)
    expect(screen.queryByRole('combobox', { name: 'Function' })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Metrics' })).toBeInTheDocument()
  })
})
