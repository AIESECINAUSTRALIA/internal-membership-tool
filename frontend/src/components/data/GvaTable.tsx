/** One function's productivity table: Metric, Goal, Actual, GvA, GAP, and the score row. */
import { Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'

import type { GvaGroup } from '../../api/types'
import { formatScore, LINE_COLUMNS } from '../../lib/gvaFormat'
import { LineCells, MetricButton } from './GvaCells'

export function GvaTable({
  group,
  selectedMetric,
  onSelectMetric,
}: {
  group: GvaGroup
  selectedMetric: string | null
  onSelectMetric: (metricKey: string) => void
}) {
  const headingId = `gva-group-${group.functionId}`
  return (
    <section aria-labelledby={headingId}>
      <Typography id={headingId} variant="h3" component="h3" sx={{ mb: 1 }}>
        {group.label}
      </Typography>
      <TableContainer>
        <Table size="small" aria-label={group.label}>
          <TableHead>
            <TableRow>
              <TableCell>Metric</TableCell>
              {LINE_COLUMNS.map((c) => (
                <TableCell key={c} align="right">
                  {c}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {group.lines.map((line) => (
              <TableRow key={line.metricKey} selected={line.metricKey === selectedMetric}>
                <TableCell>
                  <MetricButton line={line} selected={line.metricKey === selectedMetric} onSelect={onSelectMetric} />
                </TableCell>
                <LineCells line={line} />
              </TableRow>
            ))}
            <TableRow>
              <TableCell component="th" scope="row" sx={{ fontWeight: 700 }}>
                Productivity Score
              </TableCell>
              <TableCell colSpan={2} />
              <TableCell align="right" sx={{ fontWeight: 700 }}>
                {formatScore(group.score)}
              </TableCell>
              <TableCell />
            </TableRow>
          </TableBody>
        </Table>
      </TableContainer>
    </section>
  )
}
