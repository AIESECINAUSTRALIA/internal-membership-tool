/**
 * A month picker: ‹ › [December 2026 ▾].
 *
 * - The arrows step one month back or forward, and stop at `min` and `max`. They sit
 *   together on the left, so they never move when the month name gets longer or shorter
 *   ("May" vs "September"). Disabled arrows stay in place, greyed.
 * - The label is as wide as the longest month name, so nothing beside it moves either.
 *   That width comes from the text itself (see `MonthLabel`), not a guessed size.
 * - The label opens a popover: the year with ‹ › to change it, a 3 × 4 grid of months,
 *   and a "This month" button. Changing the year only changes the grid; picking a month
 *   selects it and closes the popover.
 * - The label sits inside a heading (`headingComponent`, an h2 by default), so the page
 *   keeps a real heading for the month. The arrows sit outside it, so the heading reads
 *   as just "December 2026".
 * - Keyboard: Tab between the arrows and the label, Enter to open or pick, Escape to
 *   close. MUI's Popover sends focus back to the label when it closes.
 *
 * Why not a dropdown of months: a long list (24 months and growing) covered the page and
 * was slow to scan, when most people only want this month or last month.
 *
 * Values are ISO dates on the 1st of a month ("2026-12-01"), like the rest of Home.
 */
import ArrowDropDown from '@mui/icons-material/ArrowDropDown'
import ChevronLeft from '@mui/icons-material/ChevronLeft'
import ChevronRight from '@mui/icons-material/ChevronRight'
import { Box, Button, IconButton, Popover, Stack, Typography } from '@mui/material'
import dayjs from 'dayjs'
import { useId, useState, type MouseEvent } from 'react'

import type { IsoDate } from '../api/types'

const ISO = 'YYYY-MM-DD'

interface MonthPickerProps {
  /** The selected month (its 1st). */
  value: IsoDate
  onChange: (month: IsoDate) => void
  /** The earliest month that can be picked (its 1st). */
  min: IsoDate
  /** The latest month that can be picked, and the one "This month" picks (its 1st). */
  max: IsoDate
  /** Months known to have no data: greyed, but still clickable. */
  emptyMonths?: readonly IsoDate[]
  /** The heading's id, for a section's `aria-labelledby`. */
  headingId: string
  headingComponent?: 'h1' | 'h2' | 'h3'
}

const firstOf = (month: IsoDate) => dayjs(month).startOf('month')

// Digits of equal width, so "2026" and "2027" take the same space (if the font has them).
const TABULAR = { fontVariantNumeric: 'tabular-nums' } as const

/**
 * The label's text, at a fixed width. Every month name of the year is laid in the same
 * grid cell, all but the shown one invisible, so the cell is always as wide as the
 * longest ("September 2026") in the theme's own font. The hidden ones are `aria-hidden`
 * and invisible, so screen readers and the button's name only get the shown month.
 */
function MonthLabel({ month }: { month: dayjs.Dayjs }) {
  const names = Array.from({ length: 12 }, (_, i) => month.month(i).format('MMMM YYYY'))
  const shown = month.format('MMMM YYYY')
  return (
    <Box component="span" sx={{ display: 'inline-grid', justifyItems: 'start', whiteSpace: 'nowrap', ...TABULAR }}>
      {names.map((name) => (
        <Box
          component="span"
          key={name}
          aria-hidden={name === shown ? undefined : true}
          sx={{ gridArea: '1 / 1', visibility: name === shown ? 'visible' : 'hidden' }}
        >
          {name}
        </Box>
      ))}
    </Box>
  )
}

export function MonthPicker({ value, onChange, min, max, emptyMonths = [], headingId, headingComponent = 'h2' }: MonthPickerProps) {
  const dialogTitleId = useId()
  // The label the popover hangs from; null while it's closed. Kept in state (not a ref)
  // because rendering mustn't read a ref. Focus goes back to it when the popover closes.
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const open = anchor !== null
  const selected = firstOf(value)
  const earliest = firstOf(min)
  const latest = firstOf(max)
  // The year the grid shows. It starts on the selected month's year each time it opens.
  const [year, setYear] = useState(selected.year())

  const inRange = (month: dayjs.Dayjs) => !month.isBefore(earliest) && !month.isAfter(latest)
  const step = (by: number) => {
    const next = selected.add(by, 'month')
    if (inRange(next)) onChange(next.format(ISO))
  }
  const openGrid = (event: MouseEvent<HTMLElement>) => {
    setYear(selected.year())
    setAnchor(event.currentTarget)
  }
  const close = () => setAnchor(null)
  const pick = (month: dayjs.Dayjs) => {
    onChange(month.format(ISO))
    close()
  }
  const empty = new Set(emptyMonths.map((m) => firstOf(m).format(ISO)))
  const months = Array.from({ length: 12 }, (_, i) => dayjs(new Date(year, i, 1)))

  return (
    // On a very narrow screen (320px) the label drops under the arrows rather than spill
    // out of its card. Its width is fixed, so whether it wraps depends only on the screen,
    // never on the month: stepping still moves nothing.
    <Stack direction="row" sx={{ alignItems: 'center', columnGap: 0.5, flexWrap: 'wrap' }}>
      <IconButton aria-label="Previous month" onClick={() => step(-1)} disabled={!inRange(selected.subtract(1, 'month'))}>
        <ChevronLeft />
      </IconButton>
      <IconButton aria-label="Next month" onClick={() => step(1)} disabled={!inRange(selected.add(1, 'month'))}>
        <ChevronRight />
      </IconButton>
      {/* The theme's h4 size on phones, so the arrows and the label fit on one line at 375px. */}
      <Typography id={headingId} variant="h2" component={headingComponent} sx={{ m: 0, typography: { xs: 'h4', sm: 'h2' } }}>
        <Button
          onClick={openGrid}
          endIcon={<ArrowDropDown />}
          aria-haspopup="dialog"
          aria-expanded={open}
          color="inherit"
          sx={{
            font: 'inherit',
            textTransform: 'none',
            justifyContent: 'flex-start',
            whiteSpace: 'nowrap',
            // A little less space before ▾ keeps the picker on one line on a 375px phone.
            '& .MuiButton-endIcon': { ml: 0.5 },
          }}
        >
          <MonthLabel month={selected} />
        </Button>
      </Typography>

      <Popover
        open={open}
        anchorEl={anchor}
        onClose={close}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
        slotProps={{ paper: { role: 'dialog', 'aria-labelledby': dialogTitleId, sx: { p: 2, width: '17rem' } } }}
      >
        <Typography id={dialogTitleId} sx={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>
          Choose a month
        </Typography>
        <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', mb: 1 }}>
          <IconButton aria-label="Previous year" onClick={() => setYear(year - 1)} disabled={year - 1 < earliest.year()}>
            <ChevronLeft />
          </IconButton>
          {/* Tabular digits keep the year the same width, so the arrows don't shift. */}
          <Typography variant="subtitle1" component="p" sx={TABULAR}>
            {year}
          </Typography>
          <IconButton aria-label="Next year" onClick={() => setYear(year + 1)} disabled={year + 1 > latest.year()}>
            <ChevronRight />
          </IconButton>
        </Stack>
        <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 1 }}>
          {months.map((month) => {
            const isSelected = month.isSame(selected, 'month')
            const noData = empty.has(month.format(ISO))
            return (
              <Button
                key={month.month()}
                variant={isSelected ? 'contained' : 'text'}
                aria-pressed={isSelected}
                // Starts with the visible text (WCAG 2.5.3); says the year and "no data" too.
                aria-label={`${month.format('MMM YYYY')}${noData ? ' (no data)' : ''}`}
                disabled={!inRange(month)}
                onClick={() => pick(month)}
                // Every cell is the same: equal columns, the same padding and weight whether
                // selected or not, so picking a month never resizes the grid.
                sx={{
                  minWidth: 0,
                  px: 1,
                  fontWeight: 'fontWeightMedium',
                  ...(noData && !isSelected ? { color: 'text.secondary' } : {}),
                }}
              >
                {month.format('MMM')}
              </Button>
            )
          })}
        </Box>
        <Button fullWidth sx={{ mt: 1 }} onClick={() => pick(latest)}>
          This month
        </Button>
      </Popover>
    </Stack>
  )
}
