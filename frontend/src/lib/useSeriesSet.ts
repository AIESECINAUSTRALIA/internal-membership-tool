/**
 * Loads one series per metric for a chart of several metrics (Home and the Data page,
 * the Metrics field; docs/data-page.md), in parallel, from the existing series endpoint.
 *
 * - `mode: 'month'` asks for every series by month (Home always charts by month).
 * - `mode: 'aligned'` asks for each at its natural step. If they come back mixed (EXPA
 *   sign-ups and process times only exist by month, tracked metrics come by week), the
 *   weekly ones are asked again by month, so one chart never mixes weeks and months.
 * - One series failing doesn't stop the others: it is listed in `failed`.
 * - Like the rest of Home and the Data page, an answer is kept with the request it answers,
 *   so a slow, older answer never replaces a newer one.
 * - While a new request loads, the last answer is still returned, with `updating: true`, so
 *   the chart stays on screen (and keeps its table view) instead of flashing to "Loading".
 *   Before the first answer, this returns null.
 *
 * `viewKey` is the view as JSON (or null while there is none), so the effect re-runs only
 * when the view really changes.
 */
import { useEffect, useState } from 'react'

import { useApi } from '../api/ApiContext'
import type { GvaSeries, GvaView, IsoDate } from '../api/types'

export interface SeriesSet {
  series: Map<string, GvaSeries>
  failed: string[]
  /** True while a newer request is loading: these are the previous request's answers. */
  updating: boolean
}

export function useSeriesSet(
  viewKey: string | null,
  metricKeys: string[],
  start: IsoDate,
  end: IsoDate,
  mode: 'month' | 'aligned',
): SeriesSet | null {
  const api = useApi()
  const joined = metricKeys.join(',')
  const requestKey = `${viewKey}|${joined}|${start}|${end}|${mode}`
  const [loaded, setLoaded] = useState<(Omit<SeriesSet, 'updating'> & { key: string }) | null>(null)

  useEffect(() => {
    if (!viewKey || viewKey === 'null' || !joined) return
    let cancelled = false
    const view = JSON.parse(viewKey) as GvaView
    const keys = joined.split(',')
    const fetchOne = (key: string, byMonth: boolean) =>
      byMonth ? api.getGvaSeries(view, key, start, end, 'month') : api.getGvaSeries(view, key, start, end)

    async function load() {
      let results = await Promise.allSettled(keys.map((key) => fetchOne(key, mode === 'month')))
      if (mode === 'aligned') {
        const grains = new Set(results.flatMap((r) => (r.status === 'fulfilled' ? [r.value.grain] : [])))
        if (grains.size > 1) {
          results = await Promise.all(
            results.map(async (r, i) =>
              r.status === 'fulfilled' && r.value.grain !== 'month'
                ? (await Promise.allSettled([fetchOne(keys[i], true)]))[0]
                : r,
            ),
          )
        }
      }
      if (cancelled) return
      const series = new Map<string, GvaSeries>()
      const failed: string[] = []
      results.forEach((r, i) => {
        if (r.status === 'fulfilled') series.set(keys[i], r.value)
        else failed.push(keys[i])
      })
      setLoaded({ key: requestKey, series, failed })
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [api, viewKey, joined, start, end, mode, requestKey])

  return loaded ? { ...loaded, updating: loaded.key !== requestKey } : null
}
