/**
 * EXPA and SONA numbers with GvA (no score), plus unique people (PPL) next to
 * applications, and conversion rates down the exchange funnel (docs/data-page.md).
 */
import { Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'
import dayjs from 'dayjs'

import type { ExchangePeople, GvaConversion, GvaLine, GvaTarget } from '../../api/types'
import { formatGva, formatValue } from '../../lib/gvaFormat'
import { GvaCell, MetricButton } from './GvaCells'

// Product prefix in a metric key -> EXPA's product. oGX adds every product up, and
// people can't be added across products, so it has no people count.
const PEOPLE_PRODUCT: Record<string, string | null> = { ogv: 'GV', ogta: 'GTa', ogte: 'GTe', ogx: null }
const FUNNEL_KEY = /^expa_(ogv|ogta|ogte|ogx)_([a-z_]+)$/
const STAGE_LABELS: Record<string, string> = {
  open: 'Open',
  applied: 'Applied',
  accepted: 'Accepted',
  approved: 'Approved',
  realised: 'Realised',
}
// EXPA's words: APL is the total (of applications, or of any stage), PPL the unique
// people behind it (Tech Lead, 2026-12-29).
const PERFORMANCE_COLUMNS = ['Goal', 'Total (APL)', 'People (PPL)', 'GvA', 'GAP']
const PRODUCT_LABELS: Record<string, string> = { ogv: 'oGV', ogta: 'oGTa', ogte: 'oGTe', ogx: 'oGX' }

/** Unique people for a line, or null when there's none to show. */
function peopleFor(line: GvaLine, people: ExchangePeople | null, target: GvaTarget): number | null {
  const match = FUNNEL_KEY.exec(line.metricKey)
  if (!match || !people) return null
  const product = PEOPLE_PRODUCT[match[1]]
  if (!product) return null
  const office = people.offices.find((o) => (target.level === 'australia' ? o.isAustralia : o.lcId === target.lcId))
  return office?.people.find((c) => c.product === product && c.stage === match[2])?.people ?? null
}

/** Does this line have a people count at all (a funnel stage, not opens or a process time)? */
function hasPeople(line: GvaLine): boolean {
  const match = FUNNEL_KEY.exec(line.metricKey)
  return Boolean(match && !match[2].startsWith('pt_') && match[2] !== 'open')
}

export function PerformanceTable({
  lines,
  conversions,
  lastSyncedAt,
  people,
  peopleUnavailable,
  target,
  selectedMetric,
  onSelectMetric,
}: {
  lines: GvaLine[]
  conversions: GvaConversion[]
  lastSyncedAt: string | null
  people: ExchangePeople | null
  peopleUnavailable: boolean
  target: GvaTarget
  selectedMetric: string | null
  onSelectMetric: (metricKey: string) => void
}) {
  return (
    <>
      <Typography color="text.secondary" sx={{ mb: 1 }}>
        {lastSyncedAt
          ? `EXPA numbers last synced ${dayjs(lastSyncedAt).format('D MMM YYYY, h:mm a')}.`
          : "EXPA numbers haven't been synced yet."}
        {peopleUnavailable && ' Unique people unavailable: EXPA could not be asked right now.'}
      </Typography>
      <TableContainer>
        <Table size="small" aria-label="Performance">
          <TableHead>
            <TableRow>
              <TableCell>Metric</TableCell>
              {PERFORMANCE_COLUMNS.map((c) => (
                <TableCell key={c} align="right">
                  {c}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {lines.map((line) => {
              const count = peopleFor(line, people, target)
              return (
                <TableRow key={line.metricKey} selected={line.metricKey === selectedMetric}>
                  <TableCell>
                    <MetricButton line={line} selected={line.metricKey === selectedMetric} onSelect={onSelectMetric} />
                  </TableCell>
                  <LineCellsWithPeople line={line} people={hasPeople(line) && count !== null ? count.toLocaleString('en-AU') : '–'} />
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </TableContainer>
      {conversions.length > 0 && (
        <TableContainer sx={{ mt: 2 }}>
          <Table size="small" aria-label="Conversion rates">
            <TableHead>
              <TableRow>
                <TableCell>Product</TableCell>
                <TableCell>Step</TableCell>
                <TableCell align="right">Rate</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {conversions.map((c) => (
                <TableRow key={`${c.product}-${c.fromStage}`}>
                  <TableCell>{PRODUCT_LABELS[c.product] ?? c.product}</TableCell>
                  <TableCell>
                    {STAGE_LABELS[c.fromStage] ?? c.fromStage} → {STAGE_LABELS[c.toStage] ?? c.toStage}
                  </TableCell>
                  <TableCell align="right">{formatGva(c.rate)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </>
  )
}

/** Goal and Actual, then People, then GvA and GAP. */
function LineCellsWithPeople({ line, people }: { line: GvaLine; people: string }) {
  return (
    <>
      <TableCell align="right">{formatValue(line.goal, line.aggregation)}</TableCell>
      <TableCell align="right">{formatValue(line.actual, line.aggregation)}</TableCell>
      <TableCell align="right">{people}</TableCell>
      <GvaCell gva={line.gva} />
      <TableCell align="right">{formatValue(line.gap, line.aggregation)}</TableCell>
    </>
  )
}
