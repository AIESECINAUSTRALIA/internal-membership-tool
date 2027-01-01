/**
 * Home's metric picker (docs/home-page.md): pick a function, then its metrics.
 *
 * - **Function** is a plain select. It only shows when the view covers more than one
 *   function (an LC or Australia); a function, team or member view has just the one.
 *   Picking a function starts the chart again on that function's default metric (the
 *   caller does that).
 * - **Metrics** (`MetricsField`) holds one metric or several on one chart: the function's
 *   own first, then any other function's that may join (docs/data-page.md, "Comparing
 *   metrics").
 */
import { Box, MenuItem, TextField } from '@mui/material'

import type { ChartPick, FunctionChoice } from '../../lib/metricChoices'
import { MetricsField } from '../MetricsField'

interface MetricPickerProps {
  choices: FunctionChoice[]
  functionKey: string
  /** The charted metrics, the first being the main one. */
  picks: ChartPick[]
  onFunctionChange: (functionKey: string) => void
  onPicksChange: (picks: ChartPick[]) => void
  onShowFunnel?: () => void
}

export function MetricPicker({ choices, functionKey, picks, onFunctionChange, onPicksChange, onShowFunnel }: MetricPickerProps) {
  // Two fields with no wrapper of their own, so they sit in the caller's row (Home's, beside
  // the 6/12 months switch) and wrap with it.
  return (
    <>
      {choices.length > 1 && (
        <TextField
          select
          label="Function"
          value={functionKey}
          onChange={(event) => onFunctionChange(event.target.value)}
          sx={{ minWidth: '14rem' }}
        >
          {choices.map((c) => (
            <MenuItem key={c.functionKey} value={c.functionKey}>
              {c.label}
            </MenuItem>
          ))}
        </TextField>
      )}
      {/* Its own full-width line, after Home's other controls (Function, the 6/12 switch):
          up to 8 chips need the room, or they stack into a tall column. */}
      <Box sx={{ flex: '1 1 100%', order: 1 }}>
        <MetricsField choices={choices} focus={functionKey} value={picks} onChange={onPicksChange} onShowFunnel={onShowFunnel} />
      </Box>
    </>
  )
}
