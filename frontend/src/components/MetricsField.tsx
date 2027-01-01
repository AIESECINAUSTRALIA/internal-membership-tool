/**
 * The Metrics field: the metrics on a chart (Home and the Data page; docs/data-page.md,
 * "Comparing metrics"; Tech Lead, 2026-12-31). One metric, or up to 8 on one axis.
 *
 * - The charted metrics show as chips with their full names ("oGV Applications").
 * - The list shows the focus function's metrics first, under their categories (Outreach,
 *   Exchange in funnel order, Process times…), then other functions' metrics under each
 *   function's name. The Data page has no focus function, so every group is a function.
 * - Metrics that can't join stay in the list, greyed, with the reason: another unit, the
 *   other sales funnel, a function that only compares within itself, or the limit of 8.
 *   Showing them (rather than hiding them) tells people why a metric they expect is missing.
 * - Typing filters by name, group, function or abbreviation (APL, ACC, APD, RE).
 *   Arrows move, Enter adds, Escape closes, Backspace removes the last chip.
 * - The last chip can be removed too: the chart then waits, empty, for a metric (Tech
 *   Lead, 2026-12-31). There's no clear-all button, so a full chart isn't wiped by one click.
 * - "Show the whole funnel" (when the caller has one) charts a product's 8 stages.
 *
 * The rules are in `lib/metricChoices.ts` (`compareCandidates`).
 */
import { Autocomplete, Box, Button, ListSubheader, Stack, TextField, Typography } from '@mui/material'
import { useId } from 'react'

import {
  type ChartPick,
  type CompareOption,
  type FunctionChoice,
  compareCandidates,
  matchesSearch,
} from '../lib/metricChoices'

interface MetricsFieldProps {
  choices: FunctionChoice[]
  /** The function whose metrics come first, by category (Home's Function field). */
  focus?: string
  /** The charted metrics, the first being the main one. May be empty. */
  value: ChartPick[]
  onChange: (picks: ChartPick[]) => void
  /** Shows "Show the whole funnel" when given. */
  onShowFunnel?: () => void
}

/** An option with the heading it's listed under. */
type ListedOption = CompareOption & { heading: string }

const same = (a: ChartPick, b: ChartPick) => a.functionKey === b.functionKey && a.metricKey === b.metricKey
const pickOf = (o: CompareOption): ChartPick => ({ functionKey: o.functionKey, metricKey: o.line.metricKey })

export function MetricsField({ choices, focus, value, onChange, onShowFunnel }: MetricsFieldProps) {
  const groupIdBase = useId()
  const candidates = compareCandidates(choices, value)
  // The focus function first, by category; then every other function, by its name.
  const options: ListedOption[] = [
    ...candidates.filter((o) => o.functionKey === focus).map((o) => ({ ...o, heading: o.group })),
    ...candidates.filter((o) => o.functionKey !== focus).map((o) => ({ ...o, heading: o.functionLabel })),
  ]
  const isCharted = (o: CompareOption) => value.some((p) => same(p, pickOf(o)))
  // In the order picked (the first is the main metric), not the list's order.
  const selected = value.flatMap((p) => options.filter((o) => same(p, pickOf(o))).slice(0, 1))

  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ gap: 2, alignItems: { sm: 'center' } }}>
      <Autocomplete<ListedOption, true, true>
        multiple
        disableClearable
        disableCloseOnSelect
        // Keyboard and screen-reader users can reach a greyed metric and hear why it can't be added.
        disabledItemsFocusable
        options={options}
        value={selected}
        onChange={(_, picked) => onChange(picked.map(pickOf))}
        getOptionLabel={(o) => o.line.label}
        isOptionEqualToValue={(o, v) => same(pickOf(o), pickOf(v))}
        // A charted metric reads "Already on the chart", but must stay removable.
        getOptionDisabled={(o) => !isCharted(o) && o.disabledReason !== null}
        groupBy={(o) => o.heading}
        filterOptions={(all, state) =>
          all.filter((o) => matchesSearch({ ...o, group: `${o.group} ${o.functionLabel}` }, state.inputValue))
        }
        noOptionsText="No metrics found"
        renderOption={(props, o) => {
          const { key, ...rest } = props
          const reason = isCharted(o) ? null : o.disabledReason
          return (
            <li key={key} {...rest}>
              <Box>
                <Typography component="span" sx={{ display: 'block' }}>
                  {o.name}
                </Typography>
                {reason && (
                  <Typography component="span" variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                    {reason}
                  </Typography>
                )}
              </Box>
            </li>
          )
        }}
        // Each group is a labelled list, so screen readers say which group an option is in.
        renderGroup={(params) => {
          const headingId = `${groupIdBase}-${params.key}`
          return (
            <li key={params.key}>
              <ListSubheader id={headingId} component="div" sx={{ top: 0 }}>
                {params.group}
              </ListSubheader>
              <Box component="ul" role="group" aria-labelledby={headingId} sx={{ p: 0, m: 0 }}>
                {params.children}
              </Box>
            </li>
          )
        }}
        // About 320px tall, then it scrolls (the headings stick to the top).
        slotProps={{ listbox: { sx: { maxHeight: '20rem', py: 0 } } }}
        renderInput={(params) => <TextField {...params} label="Metrics" />}
        sx={{ flex: 1 }}
      />
      {onShowFunnel && (
        <Button variant="outlined" onClick={onShowFunnel} sx={{ flexShrink: 0 }}>
          Show the whole funnel
        </Button>
      )}
    </Stack>
  )
}
