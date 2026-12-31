/**
 * Home's two-step metric picker (docs/home-page.md): the functions to pick from, and each
 * function's metrics in groups. Everything comes from the Data page's report.
 */
import { describe, expect, it } from 'vitest'

import type { GvaGroup, GvaLine, GvaReport } from '../api/types'
import { functionChoices, matchesSearch } from '../lib/metricChoices'

const line = (metricKey: string, label: string, category: string | null, functionKeys: string[] = []): GvaLine => ({
  metricKey, label, category, functionKeys, unit: 'count', aggregation: 'sum', lowerIsBetter: false,
  goal: null, actual: null, gva: null, gap: null,
})
const group = (functionKey: string, label: string, lines: GvaLine[], homeMetricKey: string | null = null): GvaGroup => ({
  functionId: functionKey, functionKey, label, score: null, lines, homeMetricKey, chartGroup: null,
})

// Out of order on purpose: the picker sorts by funnel stage, not by the report's order.
const PERFORMANCE = [
  line('expa_ogv_realised', 'oGV Realised', 'Exchange', ['ogv']),
  line('expa_ogv_pt_app_acc', 'oGV Process Time App→Acc', 'Process times', ['ogv']),
  line('expa_ogv_approval_broken', 'oGV Approvals Broken', 'Exchange', ['ogv']),
  line('expa_ogv_applied', 'oGV Applications', 'Exchange', ['ogv', 'bnm']),
  line('expa_ogv_pt_open_app', 'oGV Process Time Open→App', 'Process times', ['ogv']),
  line('expa_ogv_approved', 'oGV Approved', 'Exchange', ['ogv']),
  line('expa_ogv_accepted', 'oGV Accepted', 'Exchange', ['ogv']),
  line('expa_ogv_open', 'Opens', 'Exchange', ['ogv', 'bnm']),
  line('expa_eoi', 'EOIs', 'Exchange', ['ogv', 'bnm']),
]

const REPORT = {
  productivity: [
    group('bnm', 'Brand and Marketing (BnM)', [line('posts_created', 'Posts Created', 'Social')], 'accounts_engaged'),
    group('ogv', 'Outgoing Global Volunteer (oGV)', [
      line('initial_contact', 'Initial Contact', 'Outreach'),
      line('ec_sat', 'EC Sat', 'Outreach'),
    ], 'ec_sat'),
    group('ogx', 'Outgoing Global Exchange (oGX)', []),
  ],
  performance: PERFORMANCE,
} as unknown as GvaReport

const choice = (key: string) => functionChoices(REPORT).find((c) => c.functionKey === key)!

describe('functionChoices', () => {
  it('lists the functions that have metrics, in the report order', () => {
    expect(functionChoices(REPORT).map((c) => c.functionKey)).toEqual(['bnm', 'ogv'])
  })

  it("files EXPA numbers under the functions that use them", () => {
    expect(choice('bnm').metrics.map((m) => m.line.metricKey)).toEqual([
      'posts_created', 'expa_eoi', 'expa_ogv_open', 'expa_ogv_applied',
    ])
  })

  it('groups by category, with Exchange in funnel order, broken after its stage, then process times', () => {
    expect(choice('ogv').metrics.map((m) => [m.group, m.name])).toEqual([
      ['Outreach', 'Initial Contact'],
      ['Outreach', 'EC Sat'],
      ['Exchange', 'EOIs'],
      ['Exchange', 'Opens'],
      ['Exchange', 'Applications'],
      ['Exchange', 'Accepted'],
      ['Exchange', 'Approved'],
      ['Exchange', 'Approvals Broken'],
      ['Exchange', 'Realised'],
      ['Process times', 'Open→App'],
      ['Process times', 'App→Acc'],
    ])
  })

  it("drops the product only inside that product's function", () => {
    expect(choice('ogv').metrics.find((m) => m.line.metricKey === 'expa_ogv_applied')!.name).toBe('Applications')
    expect(choice('bnm').metrics.find((m) => m.line.metricKey === 'expa_ogv_applied')!.name).toBe('oGV Applications')
  })

  it("carries each function's home metric", () => {
    expect(choice('ogv').homeMetricKey).toBe('ec_sat')
  })

  it("puts a metric with no category under 'Other'", () => {
    const report = { productivity: [group('ogv', 'oGV', [line('x', 'Something', null)])], performance: [] } as unknown as GvaReport
    expect(functionChoices(report)[0].metrics[0].group).toBe('Other')
  })
})

describe('matchesSearch', () => {
  const ogv = () => choice('ogv').metrics
  const found = (text: string) => ogv().filter((m) => matchesSearch(m, text)).map((m) => m.name)

  it('matches the name, any case', () => {
    expect(found('ec s')).toEqual(['EC Sat'])
  })

  it('matches the group', () => {
    expect(found('process')).toEqual(['Open→App', 'App→Acc'])
  })

  it('matches the EXPA abbreviations', () => {
    expect(found('APL')).toEqual(['Applications'])
    expect(found('acc')).toContain('Accepted')
    expect(found('apd')).toEqual(['Approved'])
    expect(found('re')).toContain('Realised')
  })

  it('matches the full name too', () => {
    expect(found('ogv appl')).toEqual(['Applications'])
  })

  it('an empty search matches everything', () => {
    expect(found('  ')).toHaveLength(ogv().length)
  })
})
