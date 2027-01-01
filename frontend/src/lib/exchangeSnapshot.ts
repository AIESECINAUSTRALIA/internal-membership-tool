/**
 * Home's exchange snapshot (step 7, docs/home-page.md): for each exchange product, the
 * month's funnel from Applications to Realised, picked out of a Data page report.
 *
 * The four stages are the ones EXPA's conversion rates join up (`conversions` in the
 * backend's `core/gva.py`: applied → accepted → approved → realised), so every rate on
 * screen comes straight from the report. Nothing is calculated here.
 */
import type { GvaConversion, GvaLine, GvaReport } from '../api/types'

export type SnapshotStage = 'applied' | 'accepted' | 'approved' | 'realised'

export interface SnapshotRow {
  /** The product's key in metric keys: ogv, ogta, ogte, ogx. */
  product: string
  /** Its display name, e.g. "oGV". */
  label: string
  stages: { stage: SnapshotStage; line: GvaLine | null }[]
  rates: GvaConversion[]
}

export const SNAPSHOT_STAGES: readonly SnapshotStage[] = ['applied', 'accepted', 'approved', 'realised']

// The backend's PRODUCT_KEYS order (`core/gva.py`).
const PRODUCTS = ['ogv', 'ogta', 'ogte', 'ogx'] as const

/**
 * One row per product that has an **approved** line in the report. Marketing views only
 * carry oGV applications, so they get no snapshot rather than a row that's mostly empty.
 * Team and member views have no performance lines at all, so they get none either.
 */
export function snapshotRows(report: GvaReport): SnapshotRow[] {
  const byKey = new Map(report.performance.map((line) => [line.metricKey, line]))
  const rows: SnapshotRow[] = []
  for (const product of PRODUCTS) {
    const approved = byKey.get(`expa_${product}_approved`)
    if (!approved) continue
    rows.push({
      product,
      label: approved.label.replace(/ Approved$/, ''),
      stages: SNAPSHOT_STAGES.map((stage) => ({ stage, line: byKey.get(`expa_${product}_${stage}`) ?? null })),
      rates: report.conversions.filter((c) => c.product === product && c.fromStage !== 'open'),
    })
  }
  return rows
}
