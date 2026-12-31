import { Box, Link, Paper, Stack, Typography } from '@mui/material'
import dayjs, { type Dayjs } from 'dayjs'
import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'

import { useApi } from '../api/ApiContext'
import type { GvaReport, GvaView, IsoDate } from '../api/types'
import { useAuth } from '../auth/authContext'
import { actingMembership, actorFromMe, visibleNavItems } from '../auth/permissions'
import { type ChartLine, MetricChart } from '../components/data/MetricChart'
import { MonthPicker } from '../components/MonthPicker'
import { ExchangeSnapshot } from '../components/home/ExchangeSnapshot'
import { GvaTiles } from '../components/home/GvaTiles'
import { MetricPicker } from '../components/home/MetricPicker'
import { OptionToggleGroup } from '../components/OptionToggleGroup'
import { chartWindow, monthLabel, monthRange } from '../lib/homeMonths'
import {
  type ChartPick,
  type FunctionChoice,
  chartSlots,
  functionChoices,
  funnelPicks,
  keepAllowed,
} from '../lib/metricChoices'
import { useSeriesSet } from '../lib/useSeriesSet'
import { NAV_ITEMS } from '../navigation/navConfig'

const ISO = 'YYYY-MM-DD'
// How far back the month picker goes: this month and the 23 before it. The chart shows at
// most 12 months; the picker reaches a little further so last year can still be looked at.
const PICKER_MONTHS = 24

/**
 * The metric the chart opens on for a function: its default (`home_chart_default`) if it
 * has that metric, else the view's default, else its first metric.
 */
function openingMetric(choice: FunctionChoice, report: GvaReport): string {
  const keys = choice.metrics.map((m) => m.line.metricKey)
  for (const key of [choice.homeMetricKey, report.homeMetricKey]) {
    if (key && keys.includes(key)) return key
  }
  return keys[0]
}

/**
 * Home (spec §2A.4, MVP step 7, docs/home-page.md): one month's goal vs actual for the
 * person's own view, the exchange snapshot, and a chart of the last 6 or 12 months.
 *
 * - The view is the Data page's default (MC: Australia, LCP: their LC, LCVP or TL: their
 *   function). Members, who have no Data page, see their own numbers.
 * - The month picker (this month by default) sets the month for the tiles and the
 *   snapshot. Picking a point on the chart, or its row in the chart's table, does too.
 * - Every number comes from the Data page's endpoints, so the two pages always agree.
 *
 * `today` is a prop so tests can fix the date.
 */
export function HomePage({ today = dayjs() }: { today?: Dayjs }) {
  const api = useApi()
  const { me } = useAuth()
  const todayIso = today.format(ISO)

  // Whose numbers: the Data page's default view, or (no Data page) their own membership.
  const hasDataPage = me ? visibleNavItems(NAV_ITEMS, me.permissions).some((item) => item.key === 'data') : false
  const ownMembershipId = me ? (actingMembership(actorFromMe(me, todayIso))?.id ?? null) : null
  const view: GvaView | null = hasDataPage ? {} : ownMembershipId ? { level: 'member', membershipId: ownMembershipId } : null
  const viewKey = JSON.stringify(view)

  const [month, setMonth] = useState<IsoDate>(today.startOf('month').format(ISO))
  const { start, end } = monthRange(month, todayIso)
  const requestKey = `${viewKey}|${start}|${end}`

  // Each answer is kept with the request it answers (as on the Data page): while a newer
  // request is out, the old numbers stay with an "Updating" note, and their heading is the
  // month they belong to, never the month just picked.
  const [loaded, setLoaded] = useState<{ key: string; report?: GvaReport; failed?: boolean } | null>(null)
  useEffect(() => {
    if (viewKey === 'null') return
    let cancelled = false
    api.getGva(JSON.parse(viewKey) as GvaView, start, end).then(
      (report) => {
        if (!cancelled) setLoaded({ key: requestKey, report })
      },
      () => {
        if (!cancelled) setLoaded({ key: requestKey, failed: true })
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, viewKey, start, end, requestKey])
  const failed = loaded?.key === requestKey && loaded.failed === true
  const report = failed ? null : (loaded?.report ?? null)
  const updating = report !== null && loaded?.key !== requestKey

  // The chart: one metric, month by month, over the last 6 or 12 months.
  const [months, setMonths] = useState<'6' | '12'>('6')
  // Pick a function, then one or more metrics (docs/home-page.md). `picked` is null until
  // someone picks: the chart then shows the function's opening metric. An empty list means
  // every metric was removed: the chart waits, empty, for one.
  const [pickedFunction, setPickedFunction] = useState<string | null>(null)
  const [picked, setPicked] = useState<ChartPick[] | null>(null)
  const choices = useMemo(() => (report ? functionChoices(report) : []), [report])
  const choice = choices.find((c) => c.functionKey === pickedFunction) ?? choices[0] ?? null
  const opening: ChartPick | null =
    choice && report ? { functionKey: choice.functionKey, metricKey: openingMetric(choice, report) } : null
  const chartRange = chartWindow(todayIso, months === '12' ? 12 : 6)
  // The empty graph's x-axis: the period's months, as the chart labels them.
  const chartMonths = Array.from({ length: months === '12' ? 12 : 6 }, (_, i) =>
    dayjs(chartRange.start).add(i, 'month').format('MMM YYYY'),
  )
  const shownView = report ? JSON.stringify(view) : null

  // The charted metrics. One that no longer fits (after the month or view changes) drops
  // out quietly; if that leaves none, the chart goes back to the opening metric.
  const kept = picked ? keepAllowed(choices, picked) : []
  const fallback = opening ? [opening] : []
  const charted = picked === null ? fallback : picked.length === 0 ? [] : kept.length > 0 ? kept : fallback
  const main = charted[0] ?? null
  const chartKeys = charted.map((p) => p.metricKey)
  // Each line's colour, kept while it stays on the chart (colour follows the metric).
  const [slots, setSlots] = useState<ReadonlyMap<string, number>>(new Map())
  const lineSlots = chartSlots(chartKeys, slots)
  const updatePicks = (picks: ChartPick[]) => {
    setPicked(picks)
    setSlots(chartSlots(picks.map((p) => p.metricKey), lineSlots))
  }
  const funnel = choice ? funnelPicks(choices, choice.functionKey) : []
  const showFunnel = () => {
    setPicked(funnel)
    setSlots(new Map(funnel.map((p, i) => [p.metricKey, i])))
  }

  const chart = useSeriesSet(shownView, chartKeys, chartRange.start, chartRange.end, 'month')
  const lineOf = (pick: ChartPick) =>
    choices.find((c) => c.functionKey === pick.functionKey)?.metrics.find((m) => m.line.metricKey === pick.metricKey)?.line
  const mainSeries = main ? chart?.series.get(main.metricKey) : undefined
  const chartLines: ChartLine[] = charted.flatMap((pick) => {
    const metric = lineOf(pick)
    const series = chart?.series.get(pick.metricKey)
    return metric && series ? [{ metric, series, slot: lineSlots.get(pick.metricKey) }] : []
  })
  // Failures of the current request only (not of an older one still on screen).
  const answered = chart && !chart.updating ? chart : null
  const failedNames = charted.filter((p) => answered?.failed.includes(p.metricKey)).map((p) => lineOf(p)?.label ?? '')
  const allFailed = charted.length > 0 && failedNames.length === charted.length
  // Months the chart already shows with no number at all are greyed in the month picker.
  // Only the main metric counts (nothing extra is fetched), and 0 is a real number.
  const emptyMonths = (mainSeries?.points ?? []).filter((p) => p.actual === null).map((p) => p.start)

  if (!me) return null

  const thisMonth = today.startOf('month')

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h1" component="h1">
          Home
        </Typography>
        <Typography sx={{ mt: 0.5 }}>Welcome back, {me.person.firstName}.</Typography>
      </Box>

      {view === null ? (
        <Typography color="text.secondary">There are no numbers to show for you yet.</Typography>
      ) : (
        <Paper variant="outlined" sx={{ p: 3 }} component="section" aria-labelledby="home-month-title">
          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            sx={{ gap: 2, justifyContent: 'space-between', alignItems: { sm: 'center' }, mb: 2 }}
          >
            <Box>
              {/* The picker is the month's heading. It shows the picked month; the
                  numbers below keep the loaded month's name until the new ones arrive. */}
              <MonthPicker
                value={month}
                onChange={setMonth}
                min={thisMonth.subtract(PICKER_MONTHS - 1, 'month').format(ISO)}
                max={thisMonth.format(ISO)}
                emptyMonths={emptyMonths}
                headingId="home-month-title"
              />
              <Typography color="text.secondary">
                {hasDataPage ? (report?.target.label ?? '') : 'Your numbers'}
              </Typography>
            </Box>
          </Stack>

          {failed && <Typography role="alert">We couldn't load your numbers.</Typography>}
          {!report && !failed && <Typography role="status">Loading your numbers…</Typography>}
          {updating && report && (
            <Typography role="status" color="text.secondary" sx={{ mb: 2 }}>
              Still showing {monthLabel(report.start)}. Updating the numbers for {monthLabel(month)}…
            </Typography>
          )}
          {report && (
            <Stack spacing={3} aria-busy={updating}>
              {report.productivity.length === 0 ? (
                <Typography color="text.secondary">No tracked numbers for this month.</Typography>
              ) : (
                <GvaTiles report={report} />
              )}
              <ExchangeSnapshot report={report} />
              {hasDataPage && (
                <Link component={RouterLink} to="/data">
                  Open the Data page
                </Link>
              )}
            </Stack>
          )}
        </Paper>
      )}

      {report && choice && (
        <Paper variant="outlined" sx={{ p: 3 }} component="section" aria-label="Trend">
          <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ gap: 2, mb: 2, flexWrap: 'wrap', alignItems: { sm: 'center' } }}>
            <MetricPicker
              choices={choices}
              functionKey={choice.functionKey}
              picks={charted}
              onFunctionChange={(key) => {
                setPickedFunction(key)
                setPicked(null) // start again on the new function's default
              }}
              onPicksChange={updatePicks}
              onShowFunnel={funnel.length ? showFunnel : undefined}
            />
            <OptionToggleGroup
              value={months}
              options={[
                { value: '6' as const, label: '6 months' },
                { value: '12' as const, label: '12 months' },
              ]}
              onChange={setMonths}
              ariaLabel="Chart period"
            />
          </Stack>
          {allFailed && <Typography role="alert">We couldn't load the chart.</Typography>}
          {!allFailed && failedNames.length > 0 && (
            <Typography role="alert" sx={{ mb: 1 }}>
              We couldn't load {failedNames.join(', ')}.
            </Typography>
          )}
          {main && !chart && <Typography role="status">Loading the chart…</Typography>}
          {main && chart?.updating && (
            <Typography role="status" color="text.secondary" sx={{ mb: 1 }}>
              Updating the chart…
            </Typography>
          )}
          {/* One chart element for every state (empty, one line, several), so it isn't
              remounted when metrics change and keeps its "Show as table" choice. While a
              new set loads, the lines already loaded stay. A line that failed is left out. */}
          {(!main || chartLines.length > 0) && (
            <MetricChart
              lines={main ? chartLines : []}
              emptyLabels={chartMonths}
              onPick={(start) => setMonth(start)}
              selected={month}
              note="Shown by month. Pick a month to see its numbers above."
            />
          )}
        </Paper>
      )}
    </Stack>
  )
}
