/**
 * ‹ [date range] › and "This week": moves the Tracking tables one week per click, so
 * most columns stay on screen and you keep your place. The arrow buttons are 40px
 * targets with their own names ("Previous week", "Next week") for tooltips and
 * screen readers.
 *
 * With `unit="month"` the same control steps months ("Previous month", "This month"),
 * as Set goals does in Per week.
 */
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import { Button, IconButton, Stack, Tooltip, Typography } from '@mui/material'

export function WeekStepper({
  rangeLabel,
  onPrevious,
  onNext,
  onThisWeek,
  atThisWeek,
  unit = 'week',
  canPrevious = true,
  canNext = true,
}: {
  /** e.g. "23 Nov – 3 Jan 2027", or one week's label. */
  rangeLabel: string
  onPrevious: () => void
  onNext: () => void
  onThisWeek: () => void
  /** Already showing this week (or month): the button is greyed out. */
  atThisWeek: boolean
  unit?: 'week' | 'month'
  /** False at the first (or last) step there is, e.g. the term's first month. */
  canPrevious?: boolean
  canNext?: boolean
}) {
  const previous = `Previous ${unit}`
  const next = `Next ${unit}`
  return (
    <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
      <Tooltip title={previous}>
        {/* The span keeps the tooltip working while the button is disabled. */}
        <span>
          <IconButton aria-label={previous} onClick={onPrevious} disabled={!canPrevious} sx={{ width: 40, height: 40 }}>
            <ChevronLeftIcon />
          </IconButton>
        </span>
      </Tooltip>
      <Typography sx={{ minWidth: '16ch', textAlign: 'center', fontWeight: 500 }} aria-live="polite">
        {rangeLabel}
      </Typography>
      <Tooltip title={next}>
        <span>
          <IconButton aria-label={next} onClick={onNext} disabled={!canNext} sx={{ width: 40, height: 40 }}>
            <ChevronRightIcon />
          </IconButton>
        </span>
      </Tooltip>
      <Button size="small" variant="outlined" color="secondary" onClick={onThisWeek} disabled={atThisWeek} sx={{ minHeight: 40 }}>
        {unit === 'week' ? 'This week' : 'This month'}
      </Button>
    </Stack>
  )
}
