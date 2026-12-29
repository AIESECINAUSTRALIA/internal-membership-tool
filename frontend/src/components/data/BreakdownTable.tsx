/**
 * The selected metric one level down (Australia → LCs, LC → functions, function →
 * teams, team → members). A row's name opens that view; "Not in a team" can't be
 * opened, so it's plain text. Members' names are shown here, never exported.
 */
import { Link, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'

import type { GvaBreakdown, GvaTarget } from '../../api/types'
import { formatValue, LINE_COLUMNS } from '../../lib/gvaFormat'
import { GvaCell } from './GvaCells'

const LEVEL_NAMES: Record<GvaBreakdown['level'], string> = {
  lc: 'LC',
  function: 'function',
  team: 'team',
  member: 'member',
  none: '',
}

export function BreakdownTable({ breakdown, onOpen }: { breakdown: GvaBreakdown; onOpen: (target: GvaTarget) => void }) {
  const { metric } = breakdown
  if (breakdown.level === 'none' || breakdown.rows.length === 0) {
    return <Typography color="text.secondary">There is no level below this one to break {metric.label} down into.</Typography>
  }
  return (
    <TableContainer>
      <Table size="small" aria-label={`${metric.label} by ${LEVEL_NAMES[breakdown.level]}`}>
        <TableHead>
          <TableRow>
            <TableCell>Name</TableCell>
            <TableCell align="right">Headcount</TableCell>
            {LINE_COLUMNS.map((c) => (
              <TableCell key={c} align="right">
                {c}
              </TableCell>
            ))}
          </TableRow>
        </TableHead>
        <TableBody>
          {breakdown.rows.map((row, i) => (
            <TableRow key={i}>
              <TableCell>
                {row.target ? (
                  <Link component="button" underline="always" color="text.primary" onClick={() => onOpen(row.target!)}>
                    {row.label}
                  </Link>
                ) : (
                  row.label
                )}
              </TableCell>
              <TableCell align="right">{row.headcount}</TableCell>
              <TableCell align="right">{formatValue(row.goal, metric.aggregation)}</TableCell>
              <TableCell align="right">{formatValue(row.actual, metric.aggregation)}</TableCell>
              <GvaCell gva={row.gva} />
              <TableCell align="right">{formatValue(row.gap, metric.aggregation)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  )
}
