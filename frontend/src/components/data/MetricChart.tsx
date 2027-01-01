/**
 * One or more metrics over time.
 *
 * - **One metric:** Actual (solid, the brand blue) against Goal (a dashed grey reference
 *   line), told apart by line style and the legend, not colour alone.
 * - **Several** (up to 8, the Metrics field on Home and the Data page; docs/data-page.md):
 *   the actuals only, on one y-axis, without goal lines (Tech Lead, 2026-12-31). Each line
 *   has its colour slot from the theme's `palette.chart` (`slot`, kept while the metric
 *   stays on the chart) and its own marker shape; the 8th, which would repeat the first
 *   shape, is also dashed. The table gives each metric's actual and goal.
 * - "Show as table" gives every number as a table (WCAG).
 *
 * Every line has the same points (the caller fetches them over one range and grain).
 *
 * Home (step 7) also lets people pick a point: `onPick` gets the point's first day.
 * Clicking a mark is the mouse path; each table row's "Show this month" button is the
 * keyboard path, so the table is how a keyboard user picks (WCAG 2.1.1). `selected`
 * marks the picked point's row.
 */
import { Button, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'
import ShowChartOutlined from '@mui/icons-material/ShowChartOutlined'
import TableChartOutlined from '@mui/icons-material/TableChartOutlined'
import { useTheme } from '@mui/material/styles'
import { LineChart, lineClasses } from '@mui/x-charts/LineChart'
import dayjs from 'dayjs'
import { useState } from 'react'

import type { GvaLine, GvaSeries, IsoDate } from '../../api/types'
import { formatValue } from '../../lib/gvaFormat'

/** One metric on the chart. `slot` picks its colour from `palette.chart` (default 0). */
export interface ChartLine {
  metric: GvaLine
  series: GvaSeries
  slot?: number
}

interface MetricChartProps {
  lines: ChartLine[]
  /** Called with a point's first day when it is picked (Home's month picker). */
  onPick?: (start: IsoDate) => void
  /** The picked point's first day: its table row is marked as current. */
  selected?: IsoDate
  /** Replaces the "Shown by week / month" line under the title. */
  note?: string
  /** With no metric picked: the x-axis labels of the empty graph (Home's months). */
  emptyLabels?: string[]
}

// One per line, in slot order. x-charts has 7; the 8th repeats the first and is dashed.
const SHAPES = ['circle', 'square', 'diamond', 'triangle', 'cross', 'star', 'wye', 'circle'] as const

/** "A over time", "A and B over time", "A, B and C over time", then a count. */
function chartTitle(lines: ChartLine[]): string {
  const names = lines.map((l) => l.metric.label)
  if (names.length > 3) return `Comparing ${names.length} metrics over time`
  if (names.length === 1) return `${names[0]} over time`
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]} over time`
}

export function MetricChart({ lines, onPick, selected, note, emptyLabels = [] }: MetricChartProps) {
  const theme = useTheme()
  const [asTable, setAsTable] = useState(false)
  const first = lines[0]
  if (!first) {
    // Every metric was removed: an empty graph waits for one (Tech Lead, 2026-12-31).
    return (
      <Stack spacing={2}>
        <Typography variant="h3" component="h3">
          No metric picked
        </Typography>
        <Typography color="text.secondary">Pick a metric to show it here.</Typography>
        {/* No overlay: the line above already says what to do, in words a screen reader reads. */}
        <LineChart
          height={280}
          xAxis={[{ scaleType: 'point', data: emptyLabels }]}
          series={[]}
          slots={{ noDataOverlay: () => null }}
        />
      </Stack>
    )
  }
  const compare = lines.length > 1
  const points = first.series.points
  const grain = first.series.grain
  const title = chartTitle(lines)
  const pointLabel = (p: GvaSeries['points'][number]) =>
    grain === 'month' ? dayjs(p.start).format('MMM YYYY') : `Week of ${dayjs(p.start).format('D MMM')}`
  // Each line's numbers by point start, so a line is read at the same points as the first.
  const at = (line: ChartLine, start: IsoDate) => line.series.points.find((p) => p.start === start)
  const colourOf = (line: ChartLine) => theme.palette.chart[(line.slot ?? 0) % theme.palette.chart.length]

  const chartSeries = compare
    ? lines.map((line) => ({
        id: line.metric.metricKey,
        label: line.metric.label,
        data: points.map((p) => at(line, p.start)?.actual ?? null),
        color: colourOf(line),
        shape: SHAPES[(line.slot ?? 0) % SHAPES.length],
      }))
    : [
        { id: 'actual', label: 'Actual', data: points.map((p) => p.actual), color: theme.palette.primary.main },
        { id: 'goal', label: 'Goal', data: points.map((p) => p.goal), color: theme.palette.secondary.main, showMark: false },
      ]
  const dashed = compare
    ? lines.filter((l) => (l.slot ?? 0) === SHAPES.length - 1).map((l) => l.metric.metricKey)
    : ['goal']

  return (
    <Stack spacing={2}>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: 1 }}>
        <Typography variant="h3" component="h3">
          {title}
        </Typography>
        <Button
          variant="outlined"
          startIcon={asTable ? <ShowChartOutlined /> : <TableChartOutlined />}
          onClick={() => setAsTable((v) => !v)}
        >
          {asTable ? 'Show as chart' : 'Show as table'}
        </Button>
      </Stack>
      <Typography color="text.secondary">
        {note ??
          (grain === 'month' ? 'Shown by month: this number is only known per month.' : 'Shown by week (Monday to Sunday).')}
      </Typography>

      {asTable ? (
        // Up to 8 metrics: the table scrolls sideways in its own box, not the page.
        <TableContainer sx={{ overflowX: 'auto' }}>
          <Table size="small" aria-label={title}>
            <TableHead>
              <TableRow>
                <TableCell>{grain === 'month' ? 'Month' : 'Week'}</TableCell>
                {compare ? (
                  <>
                    {lines.map((l) => (
                      <TableCell key={l.metric.metricKey} align="right">
                        {l.metric.label}
                      </TableCell>
                    ))}
                    {lines.map((l) => (
                      <TableCell key={`${l.metric.metricKey}-goal`} align="right">
                        {l.metric.label} goal
                      </TableCell>
                    ))}
                  </>
                ) : (
                  <>
                    <TableCell align="right">Actual</TableCell>
                    <TableCell align="right">Goal</TableCell>
                  </>
                )}
                {onPick && <TableCell>Show</TableCell>}
              </TableRow>
            </TableHead>
            <TableBody>
              {points.map((p) => (
                <TableRow key={p.start} aria-current={p.start === selected ? 'true' : undefined} selected={p.start === selected}>
                  <TableCell>{pointLabel(p)}</TableCell>
                  {lines.map((l) => (
                    <TableCell key={l.metric.metricKey} align="right">
                      {formatValue(at(l, p.start)?.actual ?? null, l.metric.aggregation)}
                    </TableCell>
                  ))}
                  {lines.map((l) => (
                    <TableCell key={`${l.metric.metricKey}-goal`} align="right">
                      {formatValue(at(l, p.start)?.goal ?? null, l.metric.aggregation)}
                    </TableCell>
                  ))}
                  {onPick && (
                    <TableCell>
                      <Button size="small" onClick={() => onPick(p.start)} aria-label={`Show this ${grain}: ${pointLabel(p)}`}>
                        Show this {grain}
                      </Button>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      ) : (
        <LineChart
          height={compare ? 320 : 280}
          xAxis={[{ scaleType: 'point', data: points.map(pointLabel) }]}
          series={chartSeries}
          onMarkClick={
            onPick
              ? (_event, item) => {
                  const point = item.dataIndex === undefined ? undefined : points[item.dataIndex]
                  if (point) onPick(point.start)
                }
              : undefined
          }
          sx={{
            [`& .${lineClasses.line}`]: { strokeWidth: 2 },
            ...Object.fromEntries(
              dashed.map((id) => [`& .${lineClasses.line}[data-series="${id}"]`, { strokeDasharray: '6 4' }]),
            ),
          }}
        />
      )}
    </Stack>
  )
}
