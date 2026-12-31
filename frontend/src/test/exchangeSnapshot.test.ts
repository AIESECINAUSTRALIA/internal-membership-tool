import { describe, expect, it } from 'vitest'

import type { GvaConversion, GvaLine, GvaReport } from '../api/types'
import { snapshotRows } from '../lib/exchangeSnapshot'

const line = (metricKey: string, label: string, actual = 10): GvaLine => ({
  metricKey, label, unit: 'count', aggregation: 'sum', lowerIsBetter: false,
  goal: 20, actual, gva: actual / 20, gap: actual - 20, category: 'Exchange', functionKeys: [],
})
const rate = (product: string, fromStage: string, toStage: string, value: number): GvaConversion => ({
  product, fromStage, toStage, rate: value,
})
const report = (performance: GvaLine[], conversions: GvaConversion[] = []) =>
  ({ performance, conversions }) as Pick<GvaReport, 'performance' | 'conversions'> as GvaReport

const funnel = (product: string, label: string) => [
  line(`expa_${product}_applied`, `${label} Applications`),
  line(`expa_${product}_accepted`, `${label} Accepted`),
  line(`expa_${product}_approved`, `${label} Approved`),
  line(`expa_${product}_realised`, `${label} Realised`),
]

describe('the exchange snapshot (Home, step 7)', () => {
  it('gives one row per product, in catalog order, with its four stages', () => {
    const rows = snapshotRows(report([...funnel('ogta', 'oGTa'), ...funnel('ogv', 'oGV')]))
    expect(rows.map((r) => [r.product, r.label])).toEqual([['ogv', 'oGV'], ['ogta', 'oGTa']])
    expect(rows[0].stages.map((s) => [s.stage, s.line?.metricKey])).toEqual([
      ['applied', 'expa_ogv_applied'],
      ['accepted', 'expa_ogv_accepted'],
      ['approved', 'expa_ogv_approved'],
      ['realised', 'expa_ogv_realised'],
    ])
  })

  it('ignores broken, finished and process-time lines', () => {
    const rows = snapshotRows(report([
      ...funnel('ogv', 'oGV'),
      line('expa_ogv_approval_broken', 'oGV Approvals Broken'),
      line('expa_ogv_finished', 'oGV Finished'),
      line('expa_ogv_pt_open_app', 'oGV Process Time Open→App'),
      line('expa_ogv_open', 'Opens'),
    ]))
    expect(rows).toHaveLength(1)
    expect(rows[0].stages).toHaveLength(4)
  })

  it('a missing stage has no line', () => {
    const [applied, , approved, realised] = funnel('ogv', 'oGV')
    const rows = snapshotRows(report([applied, approved, realised]))
    expect(rows[0].stages[1]).toEqual({ stage: 'accepted', line: null })
  })

  it('no funnel lines, or only applications (a marketing view), give no rows', () => {
    expect(snapshotRows(report([]))).toEqual([])
    expect(snapshotRows(report([line('expa_ogv_applied', 'oGV Applications')]))).toEqual([])
  })

  it("rates are the product's three steps, without open → applied", () => {
    const rows = snapshotRows(report(funnel('ogv', 'oGV'), [
      rate('ogv', 'open', 'applied', 0.2),
      rate('ogv', 'applied', 'accepted', 0.5),
      rate('ogv', 'accepted', 'approved', 0.6),
      rate('ogv', 'approved', 'realised', 0.7),
      rate('ogta', 'applied', 'accepted', 0.1),
    ]))
    expect(rows[0].rates.map((r) => [r.fromStage, r.toStage, r.rate])).toEqual([
      ['applied', 'accepted', 0.5],
      ['accepted', 'approved', 0.6],
      ['approved', 'realised', 0.7],
    ])
  })
})
