/**
 * Home's exchange snapshot (step 7): each product's month (the one the report covers) from Applications to Realised,
 * with EXPA's total (APL) and GvA for every stage, and the conversion rate between
 * stages. Draws nothing when the view has no exchange funnel (members, teams, marketing).
 */
import { Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'
import { Fragment, useId } from 'react'

import type { GvaReport } from '../../api/types'
import { snapshotRows, SNAPSHOT_STAGES } from '../../lib/exchangeSnapshot'
import { formatGva, formatValue } from '../../lib/gvaFormat'
import { monthLabel } from '../../lib/homeMonths'

const STAGE_LABELS = { applied: 'Applications', accepted: 'Accepted', approved: 'Approved', realised: 'Realised' }

export function ExchangeSnapshot({ report }: { report: GvaReport }) {
  const id = useId()
  const rows = snapshotRows(report)
  if (rows.length === 0) return null
  return (
    <section aria-labelledby={id}>
      <Typography id={id} variant="h2" component="h2" sx={{ mb: 1 }}>
        {/* The report's own month: the person may have picked one other than this month. */}
        Exchange in {monthLabel(report.start)}
      </Typography>
      <TableContainer>
        <Table size="small" aria-labelledby={id}>
          <TableHead>
            <TableRow>
              <TableCell rowSpan={2}>Product</TableCell>
              {SNAPSHOT_STAGES.map((stage) => (
                <TableCell key={stage} colSpan={2} align="center">
                  {STAGE_LABELS[stage]}
                </TableCell>
              ))}
            </TableRow>
            <TableRow>
              {SNAPSHOT_STAGES.map((stage) => (
                <Fragment key={stage}>
                  <TableCell align="right">Total (APL)</TableCell>
                  <TableCell align="right">GvA</TableCell>
                </Fragment>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.product}>
                <TableCell component="th" scope="row">
                  {row.label}
                </TableCell>
                {row.stages.map(({ stage, line }) => (
                  <Fragment key={stage}>
                    <TableCell align="right">{line ? formatValue(line.actual, line.aggregation) : '–'}</TableCell>
                    <TableCell align="right">{line ? formatGva(line.gva) : '–'}</TableCell>
                  </Fragment>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {rows.some((row) => row.rates.length > 0) && (
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {rows
            .filter((row) => row.rates.length > 0)
            .map(
              (row) =>
                `${row.label}: ` +
                row.rates.map((r) => `${STAGE_LABELS[r.fromStage as keyof typeof STAGE_LABELS]} → ${STAGE_LABELS[r.toStage as keyof typeof STAGE_LABELS]} ${formatGva(r.rate)}`).join(', '),
            )
            .join('. ')}
        </Typography>
      )}
    </section>
  )
}
