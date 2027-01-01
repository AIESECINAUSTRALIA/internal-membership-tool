/**
 * The cells every Data page table shares: GvA as a percentage, and the
 * metric name as a button that picks the metric for the chart and breakdown.
 */
import { Button, TableCell } from '@mui/material'

import type { GvaLine } from '../../api/types'
import { formatGva, formatValue } from '../../lib/gvaFormat'

export function GvaCell({ gva }: { gva: number | null }) {
  return <TableCell align="right">{formatGva(gva)}</TableCell>
}

/** Goal, Actual, GvA and GAP cells for one line. */
export function LineCells({ line }: { line: Pick<GvaLine, 'goal' | 'actual' | 'gva' | 'gap' | 'aggregation'> }) {
  return (
    <>
      <TableCell align="right">{formatValue(line.goal, line.aggregation)}</TableCell>
      <TableCell align="right">{formatValue(line.actual, line.aggregation)}</TableCell>
      <GvaCell gva={line.gva} />
      <TableCell align="right">{formatValue(line.gap, line.aggregation)}</TableCell>
    </>
  )
}

export function MetricButton({
  line,
  selected,
  onSelect,
}: {
  line: GvaLine
  selected: boolean
  onSelect: (metricKey: string) => void
}) {
  return (
    <Button
      variant="text"
      size="small"
      aria-pressed={selected}
      onClick={() => onSelect(line.metricKey)}
      sx={{ textAlign: 'left', justifyContent: 'flex-start', fontWeight: selected ? 700 : 400, px: 0.5 }}
    >
      {line.label}
    </Button>
  )
}
