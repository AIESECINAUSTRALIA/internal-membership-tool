/**
 * Which metrics may share a chart (docs/data-page.md, "Comparing metrics";
 * Tech Lead, 2026-12-31):
 * - only metrics in the same unit;
 * - Exchange and Partnerships are separate sales funnels, never on one chart;
 * - Marketing may join either; exchange functions may be compared with each other;
 * - a function with no chart group compares only within itself;
 * - at most 8 metrics.
 */
import { describe, expect, it } from 'vitest'

import type { ChartGroup, GvaGroup, GvaLine, GvaReport } from '../api/types'
import {
  type ChartPick,
  MAX_CHART_METRICS,
  compareCandidates,
  functionChoices,
  funnelPicks,
  keepAllowed,
  pickFor,
} from '../lib/metricChoices'

const line = (metricKey: string, label: string, category: string, unit = 'count', functionKeys: string[] = []): GvaLine => ({
  metricKey, label, category, functionKeys, unit, aggregation: 'sum', lowerIsBetter: false,
  goal: null, actual: null, gva: null, gap: null,
})
const EXCHANGE: ChartGroup = { key: 'exchange', joinsAny: false }
const PARTNERSHIPS: ChartGroup = { key: 'partnerships', joinsAny: false }
const MARKETING: ChartGroup = { key: 'marketing', joinsAny: true }
const group = (functionKey: string, lines: GvaLine[], chartGroup: ChartGroup | null): GvaGroup => ({
  functionId: functionKey, functionKey, label: functionKey.toUpperCase(), score: null, lines, homeMetricKey: null, chartGroup,
})

const STAGES = ['applied', 'accepted', 'approved', 'approval_broken', 'realised', 'realisation_broken', 'finished', 'completed']
const funnel = (product: string) =>
  STAGES.map((stage) => line(`expa_${product}_${stage}`, `${product} ${stage}`, 'Exchange', 'count', [product]))

const REPORT = {
  productivity: [
    group('ogv', [line('ec_sat', 'EC Sat', 'Outreach')], EXCHANGE),
    group('ogta', [line('initial_contact', 'Initial Contact', 'Outreach')], EXCHANGE),
    group('bnm', [line('accounts_engaged', 'Accounts Engaged', 'Social')], MARKETING),
    group('bd', [line('bd_meeting', 'BD Meetings', 'Partners')], PARTNERSHIPS),
    group('ewa', [line('ewa_signups', 'EwA Sign Ups', 'Events')], PARTNERSHIPS),
    group('mx', [line('mx_one', 'MX One', 'People'), line('mx_two', 'MX Two', 'People')], null),
  ],
  performance: [
    ...funnel('ogv'),
    line('expa_ogta_applied', 'oGTa Applications', 'Exchange', 'count', ['ogta']),
    line('expa_ogv_pt_open_app', 'oGV Process Time Open→App', 'Process times', 'days', ['ogv']),
  ],
} as unknown as GvaReport

const CHOICES = functionChoices(REPORT)
const pick = (functionKey: string, metricKey: string): ChartPick => ({ functionKey, metricKey })
const OGV_APL = pick('ogv', 'expa_ogv_applied')

/** The reason a metric can't join `picks`, or null when it can. */
const reasonFor = (picks: ChartPick[], functionKey: string, metricKey: string) =>
  compareCandidates(CHOICES, picks).find((o) => o.functionKey === functionKey && o.line.metricKey === metricKey)!
    .disabledReason

describe('compareCandidates', () => {
  it('lets an exchange number join a marketing one', () => {
    expect(reasonFor([OGV_APL], 'bnm', 'accounts_engaged')).toBeNull()
  })

  it('lets exchange functions be compared with each other', () => {
    expect(reasonFor([OGV_APL], 'ogta', 'expa_ogta_applied')).toBeNull()
  })

  it('keeps the two sales funnels apart', () => {
    expect(reasonFor([OGV_APL], 'bd', 'bd_meeting')).toBe("Exchange and Partnerships can't be compared")
  })

  it('treats EwA as Partnerships', () => {
    expect(reasonFor([pick('bd', 'bd_meeting')], 'ewa', 'ewa_signups')).toBeNull()
    expect(reasonFor([pick('ewa', 'ewa_signups')], 'ogv', 'ec_sat')).toBe("Partnerships and Exchange can't be compared")
  })

  it('lets marketing join partnerships too', () => {
    expect(reasonFor([pick('bd', 'bd_meeting'), pick('bnm', 'accounts_engaged')], 'ewa', 'ewa_signups')).toBeNull()
  })

  it('refuses another unit', () => {
    expect(reasonFor([OGV_APL], 'ogv', 'expa_ogv_pt_open_app')).toBe('Different unit (days)')
  })

  it('keeps a function with no chart group to itself', () => {
    expect(reasonFor([pick('mx', 'mx_one')], 'mx', 'mx_two')).toBeNull()
    expect(reasonFor([pick('mx', 'mx_one')], 'bnm', 'accounts_engaged')).toBe('Only compares within its own function')
    expect(reasonFor([OGV_APL], 'mx', 'mx_one')).toBe('Only compares within its own function')
  })

  it('says when a metric is already on the chart', () => {
    expect(reasonFor([OGV_APL], 'ogv', 'expa_ogv_applied')).toBe('Already on the chart')
  })

  it('allows the whole funnel, and no ninth metric', () => {
    const all = STAGES.map((s) => pick('ogv', `expa_ogv_${s}`))
    expect(MAX_CHART_METRICS).toBe(8)
    expect(keepAllowed(CHOICES, all)).toEqual(all)
    expect(reasonFor(all, 'bnm', 'accounts_engaged')).toBe('Up to 8 metrics')
  })

  it('lists every function’s metrics, with the function named', () => {
    const options = compareCandidates(CHOICES, [OGV_APL])
    expect(options.find((o) => o.line.metricKey === 'bd_meeting')!.functionLabel).toBe('BD')
  })
})

describe('the rule follows the metric, not the heading it was picked under (final review)', () => {
  // oGV Applications is linked to oGV and to Marketing, so it is also listed under BnM.
  const shared = functionChoices({
    productivity: [
      group('bnm', [line('accounts_engaged', 'Accounts Engaged', 'Social')], MARKETING),
      group('bd', [line('bd_meeting', 'BD Meetings', 'Partners')], PARTNERSHIPS),
      group('ogv', [line('ec_sat', 'EC Sat', 'Outreach')], EXCHANGE),
    ],
    performance: [line('expa_ogv_applied', 'oGV Applications', 'Exchange', 'count', ['bnm', 'ogv'])],
  } as unknown as GvaReport)
  const reason = (picks: ChartPick[], functionKey: string, metricKey: string) =>
    compareCandidates(shared, picks).find((o) => o.functionKey === functionKey && o.line.metricKey === metricKey)!
      .disabledReason

  it('an exchange number picked under Marketing still counts as Exchange', () => {
    expect(reason([pick('bnm', 'expa_ogv_applied')], 'bd', 'bd_meeting')).toBe("Exchange and Partnerships can't be compared")
    expect(keepAllowed(shared, [pick('bnm', 'expa_ogv_applied'), pick('bd', 'bd_meeting')])).toEqual([
      pick('bnm', 'expa_ogv_applied'),
    ])
  })
})

describe('keepAllowed', () => {
  it('drops picks the report no longer has', () => {
    expect(keepAllowed(CHOICES, [OGV_APL, pick('ogv', 'gone')])).toEqual([OGV_APL])
  })

  it('drops picks that no longer fit with the first', () => {
    expect(keepAllowed(CHOICES, [pick('bd', 'bd_meeting'), pick('bnm', 'accounts_engaged'), OGV_APL])).toEqual([
      pick('bd', 'bd_meeting'),
      pick('bnm', 'accounts_engaged'),
    ])
  })
})

describe('funnelPicks', () => {
  it("gives a product's 8 stages in funnel order", () => {
    expect(funnelPicks(CHOICES, 'ogv')).toEqual(STAGES.map((s) => pick('ogv', `expa_ogv_${s}`)))
  })

  it('gives nothing for a function without a funnel', () => {
    expect(funnelPicks(CHOICES, 'bnm')).toEqual([])
    expect(funnelPicks(CHOICES, 'ogta')).toEqual([]) // only one stage in this report
  })
})

describe('pickFor', () => {
  it('files a metric under a sales-funnel function before Marketing', () => {
    const shared = functionChoices({
      productivity: [
        group('bnm', [line('accounts_engaged', 'Accounts Engaged', 'Social')], MARKETING),
        group('ogv', [line('ec_sat', 'EC Sat', 'Outreach')], EXCHANGE),
      ],
      performance: [line('expa_ogv_applied', 'oGV Applications', 'Exchange', 'count', ['bnm', 'ogv'])],
    } as unknown as GvaReport)
    expect(pickFor(shared, 'expa_ogv_applied')).toEqual(pick('ogv', 'expa_ogv_applied'))
    expect(pickFor(shared, 'accounts_engaged')).toEqual(pick('bnm', 'accounts_engaged'))
    expect(pickFor(shared, 'gone')).toBeNull()
  })
})
