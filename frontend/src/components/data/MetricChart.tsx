/**
 * The selected metric over time: Actual (solid, the brand blue) against Goal (a dashed
 * grey reference line). The two are told apart by line style and the legend, not by
 * colour alone, and "Show as table" gives the same points as a table (WCAG).
 */
import { Button, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'
import ShowChartOutlined from '@mui/icons-material/ShowChartOutlined'
import TableChartOutlined from '@mui/icons-material/TableChartOutlined'
import { useTheme } from '@mui/material/styles'
import { LineChart, lineClasses } from '@mui/x-charts/LineChart'
import dayjs from 'dayjs'
import { useState } from 'react'

import type { GvaLine, GvaSeries } from '../../api/types'
import { formatValue } from '../../lib/gvaFormat'

export function MetricChart({ metric, series }: { metric: GvaLine; series: GvaSeries }) {
  const theme = useTheme()
  const [asTable, setAsTable] = useState(false)
  const title = `${metric.label} over time`
  const pointLabel = (p: GvaSeries['points'][number]) =>
    series.grain === 'month' ? dayjs(p.start).format('MMM YYYY') : `Week of ${dayjs(p.start).format('D MMM')}`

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
        {series.grain === 'month'
          ? 'Shown by month: this number is only known per month.'
          : 'Shown by week (Monday to Sunday).'}
      </Typography>

      {asTable ? (
        <TableContainer>
          <Table size="small" aria-label={title}>
            <TableHead>
              <TableRow>
                <TableCell>{series.grain === 'month' ? 'Month' : 'Week'}</TableCell>
                <TableCell align="right">Actual</TableCell>
                <TableCell align="right">Goal</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {series.points.map((p) => (
                <TableRow key={p.start}>
                  <TableCell>{pointLabel(p)}</TableCell>
                  <TableCell align="right">{formatValue(p.actual, metric.aggregation)}</TableCell>
                  <TableCell align="right">{formatValue(p.goal, metric.aggregation)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      ) : (
        <LineChart
          height={280}
          xAxis={[{ scaleType: 'point', data: series.points.map(pointLabel) }]}
          series={[
            { id: 'actual', label: 'Actual', data: series.points.map((p) => p.actual), color: theme.palette.primary.main },
            {
              id: 'goal',
              label: 'Goal',
              data: series.points.map((p) => p.goal),
              color: theme.palette.secondary.main,
              showMark: false,
            },
          ]}
          sx={{
            [`& .${lineClasses.line}`]: { strokeWidth: 2 },
            [`& .${lineClasses.line}[data-series="goal"]`]: { strokeDasharray: '6 4' },
          }}
        />
      )}
    </Stack>
  )
}
