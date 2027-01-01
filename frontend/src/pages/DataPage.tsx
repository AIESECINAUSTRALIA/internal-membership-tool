import { Box, Button, Paper, Stack, Typography } from '@mui/material'
import { DatePicker } from '@mui/x-date-pickers/DatePicker'
import BarChartOutlined from '@mui/icons-material/BarChartOutlined'
import dayjs, { type Dayjs } from 'dayjs'
import { useEffect, useMemo, useState } from 'react'

import { useApi } from '../api/ApiContext'
import { useReferenceData } from '../api/ReferenceDataContext'
import type { ExchangePeople, GvaBreakdown, GvaReport, GvaSeries, GvaTarget, GvaView } from '../api/types'
import { useAuth } from '../auth/authContext'
import { actingPosition, actorFromMe } from '../auth/permissions'
import { BreakdownTable } from '../components/data/BreakdownTable'
import { DataBreadcrumb } from '../components/data/DataBreadcrumb'
import { GvaTable } from '../components/data/GvaTable'
import { MetricsField } from '../components/MetricsField'
import { type ChartLine, MetricChart } from '../components/data/MetricChart'
import { PerformanceTable } from '../components/data/PerformanceTable'
import { NotBuiltYetDialog } from '../components/NotBuiltYetDialog'
import { OptionToggleGroup } from '../components/OptionToggleGroup'
import { type DataPreset, PRESET_LABELS, presetRange } from '../lib/dataRanges'
import { type ChartPick, chartSlots, functionChoices, funnelPicks, keepAllowed, pickFor } from '../lib/metricChoices'
import { useSeriesSet } from '../lib/useSeriesSet'

const ISO = 'YYYY-MM-DD'
type PresetChoice = DataPreset | 'custom'

/** The view to ask for again: a target with only the ids its level needs. */
function viewOf(target: GvaTarget): GvaView {
  switch (target.level) {
    case 'australia':
      return { level: 'australia' }
    case 'lc':
      return { level: 'lc', lcId: target.lcId! }
    case 'function':
      return { level: 'function', lcId: target.lcId!, functionId: target.functionId! }
    case 'team':
      return { level: 'team', teamId: target.teamId! }
    default:
      return { level: 'member', membershipId: target.membershipId! }
  }
}

/**
 * Data (MVP step 5, docs/data-page.md): goal vs actual for any date range and level.
 *
 * - The page opens on the person's widest view (MC: Australia, LCP: their LC, LCVP or
 *   TL: their function). The breadcrumb moves back up; a breakdown row moves down.
 * - Productivity: one table per function with its Productivity Score. Performance:
 *   EXPA and SONA numbers, with unique people from EXPA when it can be asked.
 * - Picking a metric's name shows its breakdown (one level down) and its chart below.
 *
 * `today` is a prop so tests can fix the date the presets end on.
 */
export function DataPage({ today = dayjs() }: { today?: Dayjs }) {
  const api = useApi()
  const { me } = useAuth()
  const { reference } = useReferenceData()
  const [reportOpen, setReportOpen] = useState(false)

  const termLevel = useMemo(() => {
    if (!me) return 'lc' as const
    return actingPosition(actorFromMe(me, today.format(ISO)))?.level === 'mc' ? ('mc' as const) : ('lc' as const)
  }, [me, today])
  const [preset, setPreset] = useState<PresetChoice>('month')
  const [range, setRange] = useState(() => presetRange('month', today, [], 'lc'))
  const [view, setView] = useState<GvaView>({})
  const [selectedMetric, setSelectedMetric] = useState<string | null>(null)

  const start = range.start.format(ISO)
  const end = range.end.format(ISO)
  const viewKey = JSON.stringify(view)
  const requestKey = `${viewKey}|${start}|${end}`

  // Each answer is stored with the request it answers. While a new request is out, the
  // last report stays on screen; an error only shows if it belongs to the current request.
  const [loaded, setLoaded] = useState<{ key: string; report?: GvaReport; error?: string } | null>(null)
  useEffect(() => {
    let cancelled = false
    api.getGva(JSON.parse(viewKey) as GvaView, start, end).then(
      (result) => {
        if (cancelled) return
        setLoaded({ key: requestKey, report: result })
        setSelectedMetric((current) => {
          const keys = [...result.productivity.flatMap((g) => g.lines), ...result.performance].map((l) => l.metricKey)
          return current && keys.includes(current) ? current : (keys[0] ?? null)
        })
      },
      (error: unknown) => {
        if (cancelled) return
        const message = error instanceof Error ? error.message : 'Something went wrong.'
        setLoaded((current) => ({ key: requestKey, report: current?.report, error: message }))
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, viewKey, start, end, requestKey])
  const failed = loaded?.key === requestKey ? (loaded.error ?? null) : null
  // A failed request hides the old numbers: they'd sit next to dates they don't match.
  const report = failed ? null : (loaded?.report ?? null)
  // The numbers on screen are for an older request while a new one is out.
  const updating = report !== null && loaded?.key !== requestKey

  // Unique people come live from EXPA, so they load separately and never hold up the tables.
  const needsPeople = Boolean(report && report.performance.length > 0)
  const rangeKey = `${start}|${end}`
  const [peopleAnswer, setPeopleAnswer] = useState<{ key: string; people: ExchangePeople | null } | null>(null)
  useEffect(() => {
    if (!needsPeople) return
    let cancelled = false
    api.getExchangePeople(start, end).then(
      (result) => {
        if (!cancelled) setPeopleAnswer({ key: rangeKey, people: result })
      },
      () => {
        if (!cancelled) setPeopleAnswer({ key: rangeKey, people: null })
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, needsPeople, start, end, rangeKey])
  const peopleCurrent = peopleAnswer?.key === rangeKey ? peopleAnswer : null
  const people = peopleCurrent?.people ?? null
  const peopleUnavailable = peopleCurrent !== null && peopleCurrent.people === null

  // The selected metric's breakdown and chart, for the view actually shown.
  const shownViewKey = report ? JSON.stringify(viewOf(report.target)) : null
  const detailKey = `${shownViewKey}|${selectedMetric}|${start}|${end}`
  // The last answer (loaded, or failed). It stays on screen while the next one loads, so
  // the section and its Metrics field never unmount mid-edit (keyboard focus stays put).
  const [detail, setDetail] = useState<
    { key: string; breakdown: GvaBreakdown; series: GvaSeries; failed?: false } | { key: string; failed: true } | null
  >(null)
  useEffect(() => {
    if (!shownViewKey || !selectedMetric) return
    let cancelled = false
    const shown = JSON.parse(shownViewKey) as GvaView
    Promise.all([
      api.getGvaBreakdown(shown, selectedMetric, start, end),
      api.getGvaSeries(shown, selectedMetric, start, end),
    ]).then(
      ([breakdown, series]) => {
        if (!cancelled) setDetail({ key: detailKey, breakdown, series })
      },
      () => {
        // The tables above still stand; the section says the details didn't load.
        if (!cancelled) setDetail({ key: detailKey, failed: true })
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, shownViewKey, selectedMetric, start, end, detailKey])
  const detailFailed = detail?.key === detailKey && detail.failed === true
  // Shown: the current details, or the last ones while new ones load.
  const shownDetail = detail && !detail.failed && !detailFailed ? detail : null
  const detailUpdating = selectedMetric !== null && detail?.key !== detailKey

  // The Metrics field: more metrics on the selected metric's chart (docs/data-page.md,
  // "Comparing metrics"). Its first chip is the metric selected in the tables, and the
  // breakdown stays that one's. A metric that no longer fits (another view, range or
  // selected metric) drops out quietly.
  const [compared, setCompared] = useState<ChartPick[]>([])
  const [slots, setSlots] = useState<ReadonlyMap<string, number>>(new Map())
  const choices = useMemo(() => (report ? functionChoices(report) : []), [report])
  const main = selectedMetric ? pickFor(choices, selectedMetric) : null
  const shownCompared = main ? keepAllowed(choices, [main, ...compared]).slice(1) : []
  const charted = main && shownCompared.length > 0 ? [main, ...shownCompared] : []
  const fieldValue = main ? [main, ...shownCompared] : []
  const chartKeys = charted.map((p) => p.metricKey)
  const lineSlots = chartSlots(chartKeys, slots)
  // Only fetched while comparing; one metric alone uses the detail's series, as before.
  // 'aligned': a weekly and a monthly-only metric together are all shown by month.
  const comparison = useSeriesSet(shownViewKey, chartKeys, start, end, 'aligned')
  /** A metric clicked in the tables. Comparisons it hides are dropped, not kept for later. */
  const selectFromTable = (metricKey: string) => {
    setCompared(shownCompared)
    setSelectedMetric(metricKey)
  }
  const updatePicks = (picks: ChartPick[]) => {
    // Removing every chip deselects the metric: the page goes back to "pick a metric".
    if (picks.length === 0) {
      setSelectedMetric(null)
      setCompared([])
      return
    }
    // Removing the first chip makes the next one the selected metric (and its breakdown).
    if (picks[0].metricKey !== selectedMetric) setSelectedMetric(picks[0].metricKey)
    setCompared(picks.slice(1))
    setSlots(chartSlots(picks.map((p) => p.metricKey), lineSlots))
  }
  const funnel = main ? funnelPicks(choices, main.functionKey) : []
  const showFunnel = () => {
    setSelectedMetric(funnel[0].metricKey)
    setCompared(funnel.slice(1))
    setSlots(new Map(funnel.map((p, i) => [p.metricKey, i])))
  }
  const lineOf = (pick: ChartPick) =>
    choices.find((c) => c.functionKey === pick.functionKey)?.metrics.find((m) => m.line.metricKey === pick.metricKey)?.line
  const comparedLines: ChartLine[] = charted.flatMap((pick) => {
    const metric = lineOf(pick)
    const series = comparison?.series.get(pick.metricKey)
    return metric && series ? [{ metric, series, slot: lineSlots.get(pick.metricKey) }] : []
  })
  const failedNames = charted
    .filter((p) => comparison && !comparison.updating && comparison.failed.includes(p.metricKey))
    .map((p) => lineOf(p)?.label ?? '')
  // The chart's lines: none when nothing is selected (an empty graph); the selected metric's
  // own series alone; or the compared set (while it first loads, the selected one alone).
  const singleLine: ChartLine[] = shownDetail ? [{ metric: shownDetail.breakdown.metric, series: shownDetail.series }] : []
  const dataLines: ChartLine[] =
    selectedMetric === null ? [] : charted.length > 0 && comparedLines.length > 0 ? comparedLines : singleLine

  if (!me) return null

  /** The view currently shown, so a new range keeps it rather than going back to the default. */
  const shownView = report ? viewOf(report.target) : view

  const choosePreset = (next: PresetChoice) => {
    setPreset(next)
    if (next === 'custom') return
    setView(shownView)
    setRange(presetRange(next, today, reference?.terms ?? [], termLevel))
  }
  const chooseDate = (which: 'start' | 'end', value: Dayjs | null) => {
    if (!value || !value.isValid()) return
    setPreset('custom')
    setView(shownView)
    setRange((current) => ({ ...current, [which]: value }))
  }

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h1" component="h1">
          Data
        </Typography>
        <Typography color="text.secondary" sx={{ mt: 0.5, maxWidth: '65ch' }}>
          Goal vs actual for your LC, function or team, over any date range.
        </Typography>
      </Box>

      <Box>
        <Button variant="outlined" startIcon={<BarChartOutlined />} onClick={() => setReportOpen(true)}>
          Build a report
        </Button>
      </Box>
      <NotBuiltYetDialog open={reportOpen} title="Build a report" onClose={() => setReportOpen(false)}>
        This will let you build your own graphs from data within your scope. It is separate from the official NAMs,
        SONA and MTR reports.
      </NotBuiltYetDialog>

      <Paper variant="outlined" sx={{ p: 3 }} component="section" aria-labelledby="data-filters-title">
        <Typography id="data-filters-title" variant="h2" component="h2" sx={{ mb: 2 }}>
          Date range
        </Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ gap: 2, flexWrap: 'wrap', alignItems: { sm: 'center' } }}>
          <OptionToggleGroup
            value={preset === 'custom' ? null : preset}
            options={(Object.keys(PRESET_LABELS) as DataPreset[]).map((p) => ({ value: p, label: PRESET_LABELS[p] }))}
            onChange={choosePreset}
            ariaLabel="Date range"
          />
          <DatePicker
            label="Start date"
            format="DD/MM/YYYY"
            value={range.start}
            onChange={(v) => chooseDate('start', v)}
            maxDate={range.end}
          />
          <DatePicker
            label="End date"
            format="DD/MM/YYYY"
            value={range.end}
            onChange={(v) => chooseDate('end', v)}
            minDate={range.start}
          />
        </Stack>
      </Paper>

      {failed && (
        <Typography role="alert">Couldn't load the numbers: {failed}</Typography>
      )}
      {!report && !failed && <Typography role="status">Loading the numbers…</Typography>}
      {updating && (
        <Typography role="status" color="text.secondary">
          Updating the numbers for the new dates…
        </Typography>
      )}

      {report && (
        <Stack spacing={3} aria-busy={updating}>
          <DataBreadcrumb path={report.path} onOpen={(target) => setView(viewOf(target))} />

          <Paper variant="outlined" sx={{ p: 3 }} component="section" aria-labelledby="data-productivity-title">
            <Typography id="data-productivity-title" variant="h2" component="h2" sx={{ mb: 2 }}>
              Productivity, {report.target.label}
            </Typography>
            {report.productivity.length === 0 ? (
              <Typography color="text.secondary">No tracked numbers for this view.</Typography>
            ) : (
              <Stack spacing={3}>
                {report.productivity.map((group) => (
                  <GvaTable
                    key={group.functionId}
                    group={group}
                    selectedMetric={selectedMetric}
                    onSelectMetric={selectFromTable}
                  />
                ))}
              </Stack>
            )}
          </Paper>

          {report.performance.length > 0 && (
            <Paper variant="outlined" sx={{ p: 3 }} component="section" aria-labelledby="data-performance-title">
              <Typography id="data-performance-title" variant="h2" component="h2" sx={{ mb: 2 }}>
                Performance
              </Typography>
              <PerformanceTable
                lines={report.performance}
                conversions={report.conversions}
                lastSyncedAt={report.lastSyncedAt}
                people={people}
                peopleUnavailable={peopleUnavailable}
                target={report.target}
                selectedMetric={selectedMetric}
                onSelectMetric={selectFromTable}
              />
            </Paper>
          )}

          {/* Once a metric has been picked, the section stays: with its details, while new
              ones load (the last ones stay, marked as updating), when they fail, and with an
              empty graph after the last metric is removed. */}
          {detail && (
            <Paper variant="outlined" sx={{ p: 3 }} component="section" aria-labelledby="data-detail-title">
              <Typography id="data-detail-title" variant="h2" component="h2" sx={{ mb: 2 }}>
                {/* With nothing selected, the empty graph below says "No metric picked". */}
                {selectedMetric === null ? 'Chart' : (shownDetail?.breakdown.metric.label ?? '')}
              </Typography>
              <Stack spacing={3}>
                {detailUpdating && !detailFailed && (
                  <Typography role="status" color="text.secondary">
                    Updating…
                  </Typography>
                )}
                {detailFailed && <Typography role="alert">We couldn't load this metric's details.</Typography>}
                {selectedMetric !== null && shownDetail && (
                  <BreakdownTable breakdown={shownDetail.breakdown} onOpen={(target) => setView(viewOf(target))} />
                )}
                <MetricsField
                  choices={choices}
                  value={fieldValue}
                  onChange={updatePicks}
                  onShowFunnel={funnel.length ? showFunnel : undefined}
                />
                {failedNames.length > 0 && <Typography role="alert">We couldn't load {failedNames.join(', ')}.</Typography>}
                {/* One chart element for every state, so its "Show as table" choice survives. */}
                <MetricChart lines={dataLines} />
              </Stack>
            </Paper>
          )}
        </Stack>
      )}
    </Stack>
  )
}
