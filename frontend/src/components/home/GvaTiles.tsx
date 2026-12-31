/**
 * Home's goal-vs-actual tiles for one month (step 7, docs/home-page.md).
 *
 * - A function, team or member view: its Productivity Score, then one tile per tracked
 *   metric (the number, its goal and GvA).
 * - An LC or Australia view: one tile per function with that function's score.
 *
 * Every value is written out as text ("Goal 20 · GvA 130%"): nothing depends on colour.
 * The number of tiles isn't capped, so they sit in a grid that wraps.
 */
import { Box, Paper, Typography } from '@mui/material'
import { useId } from 'react'

import type { GvaReport } from '../../api/types'
import { formatGva, formatScore, formatValue } from '../../lib/gvaFormat'

function Tile({ title, value, detail }: { title: string; value: string; detail?: string }) {
  const id = useId()
  return (
    <Paper variant="outlined" component="section" aria-labelledby={id} sx={{ p: 2 }}>
      <Typography id={id} variant="subtitle2" component="h3" color="text.secondary">
        {title}
      </Typography>
      <Typography variant="h4" component="p">
        {value}
      </Typography>
      {detail && (
        <Typography variant="body2" color="text.secondary">
          {detail}
        </Typography>
      )}
    </Paper>
  )
}

export function GvaTiles({ report }: { report: GvaReport }) {
  const wide = report.target.level === 'lc' || report.target.level === 'australia'
  return (
    <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(12rem, 1fr))' }}>
      {wide
        ? report.productivity.map((group) => (
            <Tile key={group.functionKey} title={group.label} value={formatScore(group.score)} detail="Productivity Score" />
          ))
        : report.productivity.flatMap((group) => [
            <Tile key={`${group.functionKey}-score`} title="Productivity Score" value={formatScore(group.score)} />,
            ...group.lines.map((line) => (
              <Tile
                key={`${group.functionKey}-${line.metricKey}`}
                title={line.label}
                value={formatValue(line.actual, line.aggregation)}
                detail={`Goal ${formatValue(line.goal, line.aggregation)} · GvA ${formatGva(line.gva)}`}
              />
            )),
          ])}
    </Box>
  )
}
