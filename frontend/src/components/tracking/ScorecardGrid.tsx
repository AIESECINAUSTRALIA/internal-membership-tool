/**
 * The scorecard grid (MVP step 3.2 and 3.3; docs/design/tracking-and-goals.md).
 *
 * One membership's numbers: a row per metric, a column per Monday-to-Sunday week, and
 * the weekly goal beside each row. The layout copies what weekly-meeting tools such as
 * EOS scorecards use, because people read across a row to see a trend.
 *
 * Rules the grid follows (the server checks all of them again):
 * - an empty box means "not reported" and shows a dash, never 0 (D2); "Nothing to
 *   report" fills one week's empty boxes with 0;
 * - only changed boxes are sent, and clearing a box sends `null`, which deletes it;
 * - a week the person can't change shows its numbers as grey text with a lock, and the
 *   server's reason (D3, D5, D6); imported and SONA numbers are always read only (D8a);
 * - unsaved numbers are never lost without asking.
 *
 * Layout (Tech Lead, 2026-12-29): as many weeks as fit (one on a phone), the current
 * week shaded, ‹ › moving one week at a time, arrow keys between boxes. Metrics are
 * grouped under headings ("Events", "Outreach"), the header row stays in view while
 * scrolling, and a number that meets its weekly goal gets a faint green tint and a tick.
 */
import CheckIcon from '@mui/icons-material/Check'
import CheckCircleOutlineIcon from '@mui/icons-material/CheckCircleOutlineOutlined'
import LockOutlinedIcon from '@mui/icons-material/LockOutlined'
import SupervisorAccountOutlinedIcon from '@mui/icons-material/SupervisorAccountOutlined'
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from '@mui/material'
import dayjs from 'dayjs'
import { useEffect, useMemo, useRef, useState } from 'react'

import { useApi } from '../../api/ApiContext'
import type { IsoDate, TrackingCell, TrackingCellChange, TrackingGrid, TrackingWeek } from '../../api/types'
import { parseCellInput } from '../../lib/cellInput'
import {
  cellIcon,
  compactCells,
  cornerCell,
  currentColumn,
  firstColumn,
  goalMetColumn,
  scrollRegion,
} from '../../lib/tableStyles'
import { formatGoal, GRID_WEEKS, groupMetrics, lockReasonText, NOTHING_TO_TRACK } from '../../lib/tracking'
import { visuallyHidden } from '../../lib/visuallyHidden'
import { shiftWeeks, weekOf } from '../../lib/weeks'
import { GridLegend } from './GridLegend'
import { MetricName } from './MetricName'
import { NumberCell, ReadOnlyCell } from './NumberCell'
import { SaveBar, type SaveMessage } from './SaveBar'
import { useDiscardGuard } from './useDiscardGuard'
import { useFitCount } from './useFitCount'
import { WeekStepper } from './WeekStepper'

const cellKey = (metric: string, week: IsoDate) => `${metric}|${week}`
const MEETS_GOAL = 'Meets the weekly goal'

/** True when the box holds a whole number at or above the goal shown beside it.
 * Compared with the rounded goal, so what the person sees and the tick agree. */
function meetsGoal(text: string, goal: number): boolean {
  const trimmed = text.trim()
  return /^-?\d+$/.test(trimmed) && Number(trimmed) >= goal
}
const asText = (value: number | undefined) => (value === undefined ? '' : String(value))

/** Room for the metric column and the goal column, and one week column's width. */
const RESERVED_WIDTH = 200 + 110
const WEEK_COLUMN_WIDTH = 130

function lockedCellReason(cell: TrackingCell): string {
  return cell.source === 'system' ? 'From SONA' : 'Imported'
}

/** "23 Nov – 28 Dec 2026": the Monday of the first week to the Sunday of the last. */
function rangeLabel(weeks: TrackingWeek[]): string {
  if (weeks.length === 0) return ''
  if (weeks.length === 1) return weeks[0].label
  const from = dayjs(weeks[0].start)
  const to = dayjs(weeks[weeks.length - 1].end)
  return from.year() === to.year()
    ? `${from.format('D MMM')} – ${to.format('D MMM YYYY')}`
    : `${from.format('D MMM YYYY')} – ${to.format('D MMM YYYY')}`
}

export function ScorecardGrid({
  membershipId,
  label,
  onSaved,
  onDirtyChange,
}: {
  membershipId: string
  /** Names the scroll region, e.g. "Your numbers" or "Sam Lee's numbers". */
  label: string
  onSaved?: () => void
  /** Lets the page ask before switching function, person or tab. */
  onDirtyChange?: (dirty: boolean) => void
}) {
  const api = useApi()
  const thisMonday = weekOf(dayjs().format('YYYY-MM-DD'))
  const container = useRef<HTMLDivElement>(null)
  const weekCount = useFitCount(container, { columnWidth: WEEK_COLUMN_WIDTH, reserved: RESERVED_WIDTH, max: GRID_WEEKS })
  // Undefined means "the weeks up to this one".
  const [end, setEnd] = useState<IsoDate | undefined>(undefined)
  const [grid, setGrid] = useState<TrackingGrid | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  // Only boxes the person has typed into, as typed. Everything else shows the saved value.
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  // Weeks where "Nothing to report" was pressed since the last save, shown as pressed.
  const [nothingToReport, setNothingToReport] = useState<Set<IsoDate>>(new Set())
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<SaveMessage | null>(null)
  // Bumped after a save, to read the saved numbers back from the server.
  const [reloads, setReloads] = useState(0)

  useEffect(() => {
    let cancelled = false
    api.getTrackingGrid(membershipId, end, weekCount).then(
      (next) => {
        if (cancelled) return
        setLoadFailed(false)
        setGrid(next)
        setDrafts({})
        setNothingToReport(new Set())
      },
      () => {
        if (!cancelled) setLoadFailed(true)
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, membershipId, end, weekCount, reloads])

  const saved = useMemo(() => {
    const byKey = new Map<string, TrackingCell>()
    for (const cell of grid?.cells ?? []) byKey.set(cellKey(cell.metric, cell.week), cell)
    return byKey
  }, [grid])

  // Work out, from the drafts, what's changed and what's wrong.
  const { changes, errors } = useMemo(() => {
    const found: TrackingCellChange[] = []
    const problems: Record<string, string> = {}
    if (!grid) return { changes: found, errors: problems }
    for (const [key, text] of Object.entries(drafts)) {
      const [metricKey, week] = key.split('|')
      const metric = grid.metrics.find((m) => m.key === metricKey)
      if (!metric) continue
      const parsed = parseCellInput(text, metric)
      if (!parsed.ok) {
        problems[key] = parsed.error
        continue
      }
      const before = saved.get(key)?.value ?? null
      if (parsed.value !== before) found.push({ week, metric: metricKey, value: parsed.value })
    }
    return { changes: found, errors: problems }
  }, [drafts, grid, saved])

  const dirty = changes.length > 0 || Object.keys(errors).length > 0
  const { guard, dialog } = useDiscardGuard(dirty)

  useEffect(() => {
    onDirtyChange?.(dirty)
  }, [dirty, onDirtyChange])
  // Leaving the grid (switching tab or person) takes its unsaved numbers with it.
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])

  // Closing or reloading the browser tab: the browser shows its own warning.
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  if (loadFailed) return <Alert severity="error">Couldn't load these numbers. Try again.</Alert>
  if (!grid) return <CircularProgress aria-label="Loading numbers" />
  if (grid.metrics.length === 0) return <Typography color="text.secondary">{NOTHING_TO_TRACK}</Typography>

  const lastWeek = grid.weeks[grid.weeks.length - 1]
  const groups = groupMetrics(grid.metrics)
  const shownOrder = groups.flatMap((group) => group.metrics)
  const isLocked = (week: TrackingWeek, key: string) => !week.editable || (saved.get(key)?.locked ?? false)
  const textOf = (key: string) => drafts[key] ?? asText(saved.get(key)?.value)
  /** The weekly goal as shown (rounded), for the last week shown unless a week is
   * given; null when there's none (0 means "no goal"). */
  const goalFor = (metric: string, week: IsoDate = lastWeek.start) => {
    const found = grid.weeklyGoals.find((g) => g.metric === metric && g.week === week)
    return found && found.value !== 0 ? formatGoal(found.value) : null
  }
  const setText = (key: string, text: string) => {
    setMessage(null)
    setDrafts((current) => ({ ...current, [key]: text }))
  }

  const fillWeekWithZero = (week: TrackingWeek) => {
    setMessage(null)
    setNothingToReport((current) => new Set(current).add(week.start))
    setDrafts((current) => {
      const next = { ...current }
      for (const metric of grid.metrics) {
        const key = cellKey(metric.key, week.start)
        const text = next[key] ?? asText(saved.get(key)?.value)
        if (text.trim() === '' && !isLocked(week, key)) next[key] = '0'
      }
      return next
    })
  }

  const save = async () => {
    setSaving(true)
    const result = await api.saveTracking(membershipId, changes)
    setSaving(false)
    if (result.status === 'rejected') {
      setMessage({ severity: 'error', text: result.message })
      return
    }
    setMessage({ severity: 'success', text: 'Saved.' })
    setDrafts({})
    onSaved?.()
    setReloads((n) => n + 1)
  }

  const showWeeksEnding = (nextEnd: IsoDate) =>
    guard(() => {
      setMessage(null)
      setEnd(nextEnd)
    })

  return (
    <Stack spacing={2} ref={container}>
      <WeekStepper
        rangeLabel={rangeLabel(grid.weeks)}
        onPrevious={() => showWeeksEnding(shiftWeeks(lastWeek.start, -1))}
        onNext={() => showWeeksEnding(shiftWeeks(lastWeek.start, 1))}
        onThisWeek={() => showWeeksEnding(thisMonday)}
        atThisWeek={lastWeek.start === thisMonday}
      />

      <Box role="region" aria-label={label} tabIndex={0} sx={scrollRegion}>
        <Table size="small" stickyHeader data-cell-grid sx={compactCells}>
          <TableHead>
            <TableRow>
              <TableCell component="th" scope="col" sx={cornerCell}>
                Metric
              </TableCell>
              {grid.weeks.map((week) => {
                const current = week.start === thisMonday
                const pressed = nothingToReport.has(week.start)
                return (
                  <TableCell
                    key={week.start}
                    component="th"
                    scope="col"
                    align="center"
                    sx={{ ...(current ? currentColumn : {}), width: WEEK_COLUMN_WIDTH, verticalAlign: 'top' }}
                  >
                    <Stack spacing={0.5} sx={{ alignItems: 'center' }}>
                      {/* Always there, empty except this week, so every column's button
                          sits on the same line. */}
                      <Typography variant="caption" component="span" sx={{ fontWeight: 700, minHeight: '1.45em' }}>
                        {current ? 'This week' : ''}
                      </Typography>
                      <Box component="span" sx={{ whiteSpace: 'nowrap' }}>
                        {week.label}
                      </Box>
                      {week.editable ? (
                        <Button
                          size="small"
                          variant={pressed ? 'contained' : 'outlined'}
                          aria-pressed={pressed}
                          aria-label={`Nothing to report for ${week.label}`}
                          startIcon={pressed ? <CheckIcon /> : undefined}
                          onClick={() => fillWeekWithZero(week)}
                          sx={{ whiteSpace: 'nowrap' }}
                        >
                          Nothing to report
                        </Button>
                      ) : (
                        <Tooltip title={lockReasonText(week.lockReason)}>
                          <Stack
                            direction="row"
                            tabIndex={0}
                            sx={{ alignItems: 'center', gap: 0.5, color: 'text.secondary', minHeight: 44 }}
                          >
                            <LockOutlinedIcon fontSize="small" aria-hidden />
                            <Typography variant="body2">Locked</Typography>
                            <Box component="span" sx={visuallyHidden}>
                              {lockReasonText(week.lockReason)}
                            </Box>
                          </Stack>
                        </Tooltip>
                      )}
                    </Stack>
                  </TableCell>
                )
              })}
              <TableCell component="th" scope="col" align="center" sx={{ width: 110 }}>
                Goal / week
              </TableCell>
            </TableRow>
          </TableHead>
          {groups.map((group) => (
            <TableBody key={group.heading ?? 'all'}>
              {group.heading && (
                <TableRow>
                  <TableCell component="th" scope="rowgroup" sx={{ ...firstColumn, pt: 1.5 }}>
                    {group.heading}
                  </TableCell>
                  <TableCell colSpan={grid.weeks.length + 1} />
                </TableRow>
              )}
              {group.metrics.map((metric) => {
                // Row number for the arrow keys: the order rows are shown in, across groups.
                const metricIndex = shownOrder.indexOf(metric)
                const goal = goalFor(metric.key)
                return (
                  <TableRow key={metric.key}>
                    <TableCell component="th" scope="row" sx={firstColumn}>
                      <MetricName label={metric.label} description={metric.description} />
                    </TableCell>
                    {grid.weeks.map((week, weekIndex) => {
                      const key = cellKey(metric.key, week.start)
                      const cell = saved.get(key)
                      const byLeader = cell?.source === 'leader' && drafts[key] === undefined
                      const boxLabel = `${metric.label}, week ${week.label}`
                      const current = week.start === thisMonday
                      const weekGoal = goalFor(metric.key, week.start)
                      const meets = weekGoal !== null && meetsGoal(textOf(key), weekGoal)
                      const notes = [byLeader ? 'Entered by your team leader' : null, meets ? MEETS_GOAL : null]
                        .filter(Boolean)
                        .join('. ')
                      return (
                        <TableCell
                          key={week.start}
                          align="center"
                          sx={{
                            position: 'relative',
                            ...(current ? currentColumn : {}),
                            ...(meets ? goalMetColumn : {}),
                          }}
                        >
                          {byLeader && (
                            <Tooltip title="Entered by your team leader">
                              <Box component="span" sx={cellIcon('left')}>
                                <SupervisorAccountOutlinedIcon fontSize="small" aria-hidden />
                              </Box>
                            </Tooltip>
                          )}
                          {isLocked(week, key) ? (
                            <ReadOnlyCell
                              value={cell?.value}
                              label={boxLabel}
                              reason={[
                                cell?.locked ? lockedCellReason(cell) : lockReasonText(week.lockReason),
                                meets ? MEETS_GOAL : null,
                              ]
                                .filter(Boolean)
                                .join('. ')}
                            />
                          ) : (
                            <NumberCell
                              value={textOf(key)}
                              onChange={(text) => setText(key, text)}
                              label={boxLabel}
                              error={errors[key] ?? null}
                              note={notes || undefined}
                              row={metricIndex}
                              col={weekIndex}
                            />
                          )}
                          {meets && (
                            <Box component="span" sx={{ ...cellIcon('right'), color: 'success.dark' }}>
                              <CheckCircleOutlineIcon fontSize="small" aria-hidden />
                            </Box>
                          )}
                        </TableCell>
                      )
                    })}
                    <TableCell align="center">{goal === null ? '—' : goal}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          ))}
        </Table>
      </Box>

      <GridLegend />
      <SaveBar
        dirty={dirty}
        canSave={changes.length > 0 && Object.keys(errors).length === 0}
        saving={saving}
        message={message}
        onSave={save}
      />
      {dialog}
    </Stack>
  )
}
