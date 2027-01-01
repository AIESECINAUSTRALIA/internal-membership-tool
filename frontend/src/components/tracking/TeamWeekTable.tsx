/**
 * The team table (MVP step 3.3, decision D4; docs/design/tracking-and-goals.md).
 *
 * A team leader fills in the whole team's numbers for one week, usually during the
 * weekly team meeting: one row per person, one column per metric. It saves through the
 * same rules as the scorecard grid (the server checks each person separately, and the
 * whole save is refused if any row is refused, naming that row).
 */
import CheckIcon from '@mui/icons-material/Check'
import ErrorOutlinedIcon from '@mui/icons-material/ErrorOutlined'
import {
  Box,
  Button,
  CircularProgress,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material'
import dayjs from 'dayjs'
import { useEffect, useMemo, useState } from 'react'

import { useApi } from '../../api/ApiContext'
import { useReferenceData } from '../../api/ReferenceDataContext'
import type { IsoDate, TeamWeek, TeamWeekChange, TeamWeekRow, TrackableTeam } from '../../api/types'
import { useAuth } from '../../auth/authContext'
import { widestScope } from '../../auth/permissions'
import { parseCellInput } from '../../lib/cellInput'
import { compactCells, cornerCell, firstColumn, scrollRegion } from '../../lib/tableStyles'
import { visuallyHidden } from '../../lib/visuallyHidden'
import { shiftWeeks, weekOf } from '../../lib/weeks'
import { GridLegend } from './GridLegend'
import { MetricName } from './MetricName'
import { NumberCell, ReadOnlyCell } from './NumberCell'
import { SaveBar, type SaveMessage } from './SaveBar'
import { useDiscardGuard } from './useDiscardGuard'
import { WeekStepper } from './WeekStepper'

const cellKey = (membershipId: string, metric: string) => `${membershipId}|${metric}`
const asText = (value: number | undefined) => (value === undefined ? '' : String(value))

function rowLockedReason(row: TeamWeekRow, metric: string): string {
  if (row.lockedMetrics.includes(metric)) return 'Imported or from SONA'
  return "You can't change this week for this person."
}

export function TeamWeekTable({ onDirtyChange }: { onDirtyChange?: (dirty: boolean) => void }) {
  const api = useApi()
  const { me } = useAuth()
  const { reference } = useReferenceData()
  // MC users can track every LC, so they pick one first (the server asks for it too).
  const needsLc = me ? widestScope(me.permissions, 'kpi_record', 'create') === 'all' : false
  const [lcId, setLcId] = useState<string | null>(null)
  const [teams, setTeams] = useState<TrackableTeam[] | null>(null)
  const [teamId, setTeamId] = useState<string | null>(null)
  const [weekStart, setWeekStart] = useState<IsoDate>(() => weekOf(dayjs().format('YYYY-MM-DD')))
  const [table, setTable] = useState<TeamWeek | null>(null)
  const [reloads, setReloads] = useState(0)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<SaveMessage | null>(null)
  const [refusedRow, setRefusedRow] = useState<string | null>(null)
  // Rows where "Nothing to report" was pressed since the last save, shown as pressed.
  const [nothingToReport, setNothingToReport] = useState<Set<string>>(new Set())
  const thisMonday = weekOf(dayjs().format('YYYY-MM-DD'))

  useEffect(() => {
    if (needsLc && !lcId) return
    let cancelled = false
    api.listTrackableTeams(lcId ?? undefined).then(
      (found) => {
        if (cancelled) return
        setTeams(found)
        setTeamId((current) => (found.some((t) => t.teamId === current) ? current : (found[0]?.teamId ?? null)))
      },
      () => {
        if (!cancelled) setTeams([])
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, needsLc, lcId])

  useEffect(() => {
    if (!teamId) return
    let cancelled = false
    api.getTeamWeek(teamId, weekStart).then(
      (next) => {
        if (cancelled) return
        setTable(next)
        setDrafts({})
        setNothingToReport(new Set())
      },
      () => {
        if (!cancelled) setTable(null)
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, teamId, weekStart, reloads])

  const { changedRows, errors } = useMemo(() => {
    const rows = new Map<string, TeamWeekChange>()
    const problems: Record<string, string> = {}
    if (!table) return { changedRows: [] as TeamWeekChange[], errors: problems }
    for (const [key, text] of Object.entries(drafts)) {
      const [membershipId, metricKey] = key.split('|')
      const metric = table.metrics.find((m) => m.key === metricKey)
      const row = table.rows.find((r) => r.membershipId === membershipId)
      if (!metric || !row) continue
      const parsed = parseCellInput(text, metric)
      if (!parsed.ok) {
        problems[key] = parsed.error
        continue
      }
      if (parsed.value === (row.cells[metricKey] ?? null)) continue
      const change = rows.get(membershipId) ?? { membershipId, values: {} }
      change.values[metricKey] = parsed.value
      rows.set(membershipId, change)
    }
    return { changedRows: [...rows.values()], errors: problems }
  }, [drafts, table])

  const dirty = changedRows.length > 0 || Object.keys(errors).length > 0
  const { guard, dialog } = useDiscardGuard(dirty)

  useEffect(() => {
    onDirtyChange?.(dirty)
  }, [dirty, onDirtyChange])
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const lcPicker = needsLc && (
    <TextField
      select
      label="LC"
      value={lcId ?? ''}
      onChange={(e) => guard(() => setLcId(e.target.value))}
      sx={{ minWidth: 200 }}
    >
      {(reference?.lcs ?? [])
        .filter((lc) => lc.type === 'lc' && lc.active)
        .map((lc) => (
          <MenuItem key={lc.id} value={lc.id}>
            {lc.name}
          </MenuItem>
        ))}
    </TextField>
  )

  if (needsLc && !lcId) {
    return (
      <Stack spacing={2}>
        {lcPicker}
        <Typography color="text.secondary">Choose an LC to see its teams.</Typography>
      </Stack>
    )
  }
  if (teams === null) return <CircularProgress aria-label="Loading teams" />
  if (teams.length === 0) {
    return (
      <Stack spacing={2}>
        {lcPicker}
        <Typography color="text.secondary">There are no teams you can enter numbers for.</Typography>
      </Stack>
    )
  }

  const isLocked = (row: TeamWeekRow, metric: string) => !row.editable || row.lockedMetrics.includes(metric)
  const textOf = (row: TeamWeekRow, metric: string) =>
    drafts[cellKey(row.membershipId, metric)] ?? asText(row.cells[metric])
  const setText = (key: string, text: string) => {
    setMessage(null)
    setRefusedRow(null)
    setDrafts((current) => ({ ...current, [key]: text }))
  }

  const fillRowWithZero = (row: TeamWeekRow) => {
    if (!table) return
    setMessage(null)
    setNothingToReport((current) => new Set(current).add(row.membershipId))
    setDrafts((current) => {
      const next = { ...current }
      for (const metric of table.metrics) {
        const key = cellKey(row.membershipId, metric.key)
        const text = next[key] ?? asText(row.cells[metric.key])
        if (text.trim() === '' && !isLocked(row, metric.key)) next[key] = '0'
      }
      return next
    })
  }

  const save = async () => {
    if (!teamId || !table) return
    setSaving(true)
    const result = await api.saveTeamWeek(teamId, table.week.start, changedRows)
    setSaving(false)
    if (result.status === 'rejected') {
      setMessage({ severity: 'error', text: result.message })
      setRefusedRow(result.membershipId)
      return
    }
    setMessage({ severity: 'success', text: 'Saved.' })
    setRefusedRow(null)
    setDrafts({})
    setReloads((n) => n + 1)
  }

  const showWeek = (start: IsoDate) =>
    guard(() => {
      setMessage(null)
      setWeekStart(start)
    })

  const reported = table ? table.rows.filter((row) => Object.keys(row.cells).length > 0).length : 0

  return (
    <Stack spacing={2}>
      <Stack direction="row" sx={{ gap: 2, flexWrap: 'wrap', alignItems: 'center' }}>
        {lcPicker}
        <TextField
          select
          label="Team"
          value={teamId ?? ''}
          onChange={(e) => guard(() => setTeamId(e.target.value))}
          sx={{ minWidth: 220 }}
        >
          {teams.map((team) => (
            <MenuItem key={team.teamId} value={team.teamId}>
              {team.name}
            </MenuItem>
          ))}
        </TextField>
      </Stack>
      <WeekStepper
        rangeLabel={table?.week.label ?? ''}
        onPrevious={() => showWeek(shiftWeeks(weekStart, -1))}
        onNext={() => showWeek(shiftWeeks(weekStart, 1))}
        onThisWeek={() => showWeek(thisMonday)}
        atThisWeek={weekStart === thisMonday}
      />

      {!table ? (
        <CircularProgress aria-label="Loading the team's numbers" />
      ) : table.rows.length === 0 ? (
        <Typography color="text.secondary">Nobody you can enter numbers for is on this team that week.</Typography>
      ) : (
        <>
          <Box
            role="region"
            aria-label={`${table.teamName}, week ${table.week.label}`}
            tabIndex={0}
            sx={scrollRegion}
          >
            <Table size="small" stickyHeader data-cell-grid sx={compactCells}>
              <TableHead>
                <TableRow>
                  <TableCell component="th" scope="col" sx={cornerCell}>
                    Person
                  </TableCell>
                  {table.metrics.map((metric) => (
                    <TableCell
                      key={metric.key}
                      component="th"
                      scope="col"
                      align="center"
                      sx={{ minWidth: 96, maxWidth: 140, whiteSpace: 'normal', verticalAlign: 'bottom' }}
                    >
                      <MetricName label={metric.label} description={metric.description} />
                    </TableCell>
                  ))}
                  <TableCell component="th" scope="col">
                    <Box component="span" sx={visuallyHidden}>
                      Actions
                    </Box>
                  </TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {table.rows.map((row, rowIndex) => {
                  const pressed = nothingToReport.has(row.membershipId)
                  return (
                    <TableRow key={row.membershipId}>
                      <TableCell component="th" scope="row" sx={firstColumn}>
                        <span>{row.name}</span>
                        <Typography variant="body2" color="text.secondary">
                          {row.positionLabel}
                        </Typography>
                        {refusedRow === row.membershipId && (
                          <Stack direction="row" sx={{ alignItems: 'center', gap: 0.5, color: 'error.main' }}>
                            <ErrorOutlinedIcon fontSize="small" aria-hidden />
                            <Typography variant="body2">Not saved</Typography>
                          </Stack>
                        )}
                      </TableCell>
                      {table.metrics.map((metric, metricIndex) => {
                        const key = cellKey(row.membershipId, metric.key)
                        const boxLabel = `${metric.label}, ${row.name}`
                        return (
                          <TableCell key={metric.key} align="center">
                            {isLocked(row, metric.key) ? (
                              <ReadOnlyCell
                                value={row.cells[metric.key]}
                                label={boxLabel}
                                reason={rowLockedReason(row, metric.key)}
                              />
                            ) : (
                              <NumberCell
                                value={textOf(row, metric.key)}
                                onChange={(text) => setText(key, text)}
                                label={boxLabel}
                                error={errors[key] ?? null}
                                row={rowIndex}
                                col={metricIndex}
                              />
                            )}
                          </TableCell>
                        )
                      })}
                      <TableCell>
                        {row.editable && (
                          <Button
                            size="small"
                            variant={pressed ? 'contained' : 'outlined'}
                            aria-pressed={pressed}
                            aria-label={`Nothing to report for ${row.name}`}
                            startIcon={pressed ? <CheckIcon /> : undefined}
                            onClick={() => fillRowWithZero(row)}
                            sx={{ whiteSpace: 'nowrap' }}
                          >
                            Nothing to report
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </Box>
          <Typography color="text.secondary">
            {reported} of {table.rows.length} people have entered numbers this week
          </Typography>
          <GridLegend showLeader={false} />
        </>
      )}

      <SaveBar
        dirty={dirty}
        canSave={changedRows.length > 0 && Object.keys(errors).length === 0}
        saving={saving}
        message={message}
        onSave={save}
      />
      {dialog}
    </Stack>
  )
}
