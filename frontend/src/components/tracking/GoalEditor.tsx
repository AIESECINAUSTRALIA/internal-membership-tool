/**
 * Set goals (MVP section 11, step 3.5; docs/design/tracking-and-goals.md).
 *
 * Pick who the goals are for (a function of an LC, a team, or one person), then fill
 * in a goal per metric per month of the term (D11).
 *
 * "Per week" shows one month's weeks (a week belongs to the month its Monday is in) and
 * sets goals for **specific weeks** (Tech Lead, 2026-12-29). A week with no goal of its
 * own uses the month's goal spread over the month, shown as a grey hint in the box;
 * typing a number replaces that for this week only. Monthly goals, and so reports,
 * don't change.
 *
 * Rules shown here, checked again by the server:
 * - a function goal can only be set by the function that owns the metric (D10);
 * - a month: 0 or an empty box means "no goal" (D11), shown as a dash;
 * - a week: empty means "use the month's goal"; 0 means "no goal this week";
 * - whole numbers only.
 */
import {
  Box,
  Chip,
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
import type {
  GoalChange,
  GoalMetric,
  GoalSheet,
  GoalTarget,
  GoalTargets,
  IsoDate,
  MemberRole,
  MemberSummaryRow,
  WeekGoalChange,
} from '../../api/types'
import { useAuth } from '../../auth/authContext'
import { widestScope } from '../../auth/permissions'
import { parseCellInput } from '../../lib/cellInput'
import { fullName, roleLabel } from '../../lib/labels'
import { OptionToggleGroup } from '../OptionToggleGroup'
import { compactCells, cornerCell, firstColumn, scrollRegion } from '../../lib/tableStyles'
import { formatGoal, openingMonth } from '../../lib/tracking'
import { mondaysOf, weekLabel } from '../../lib/weeks'
import { WeekStepper } from './WeekStepper'
import { GridLegend } from './GridLegend'
import { MetricName } from './MetricName'
import { NumberCell, ReadOnlyCell } from './NumberCell'
import { PersonSearch } from './PersonSearch'
import { SaveBar, type SaveMessage } from './SaveBar'
import { useDiscardGuard } from './useDiscardGuard'

type Mode = 'month' | 'week'

/** The "Goals for" picker's value: `function:<lcId>:<functionId>`, `team:<lcId>:<teamId>`
 * or `person`. */
type Choice = string
const PERSON: Choice = 'person'

// Month and week keys differ even on a date that is both a 1st and a Monday.
const cellKey = (metric: string, month: IsoDate) => `${metric}|m|${month}`
const weekKey = (metric: string, week: IsoDate) => `${metric}|w|${week}`
const monthLabel = (month: IsoDate) => dayjs(month).format('MMM YYYY')
const today = () => dayjs().format('YYYY-MM-DD')

/** A month's goal as one week's share: counts spread over the month's days (× 7 ÷
 * days), averages and latest values unchanged. The same rule as the tracking grid. */
function spread(metric: GoalMetric, month: IsoDate, monthly: number): number {
  return metric.aggregation === 'sum' ? formatGoal((monthly * 7) / dayjs(month).daysInMonth()) : monthly
}

/** One column of the goal table: a month, or (Per week) one week of a month. */
interface Column {
  key: IsoDate
  label: string
  kind: Mode
}

function choiceTarget(choice: Choice, person: { row: MemberSummaryRow; role: MemberRole } | null): GoalTarget | null {
  const [level, lcId, id] = choice.split(':')
  if (level === 'function') return { level: 'function', lcId, functionId: id }
  if (level === 'team') return { level: 'team', lcId, teamId: id }
  if (choice === PERSON && person) return { level: 'member', lcId: person.row.lc.id, membershipId: person.role.membershipId }
  return null
}

export function GoalEditor({ onDirtyChange }: { onDirtyChange?: (dirty: boolean) => void }) {
  const api = useApi()
  const { me } = useAuth()
  const { reference } = useReferenceData()
  // MC users set goals for every LC, so they pick one first.
  const needsLc = me
    ? widestScope(me.permissions, 'kpi_goal', 'create') === 'all' ||
      widestScope(me.permissions, 'function_goal', 'create') === 'all'
    : false
  const [lcId, setLcId] = useState<string | null>(null)
  const [targets, setTargets] = useState<GoalTargets | null>(null)
  const [choice, setChoice] = useState<Choice | null>(null)
  const [person, setPerson] = useState<{ row: MemberSummaryRow; role: MemberRole } | null>(null)
  const [mode, setMode] = useState<Mode>('month')
  // Per week: which month's weeks are shown (null = the month it opens on).
  const [weekMonth, setWeekMonth] = useState<IsoDate | null>(null)
  const [sheet, setSheet] = useState<GoalSheet | null>(null)
  // The sheet the server refused (a 404: not yours to see), so it isn't "loading" forever.
  const [refusedTarget, setRefusedTarget] = useState<GoalTarget | null>(null)
  const [reloads, setReloads] = useState(0)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<SaveMessage | null>(null)

  useEffect(() => {
    if (needsLc && !lcId) return
    let cancelled = false
    api.getGoalTargets(lcId ?? undefined).then(
      (found) => {
        if (cancelled) return
        setTargets(found)
        const first = found.functions[0]
          ? `function:${found.functions[0].lcId}:${found.functions[0].functionId}`
          : found.teams[0]
            ? `team:${found.teams[0].lcId}:${found.teams[0].teamId}`
            : PERSON
        setChoice(first)
      },
      () => {
        if (!cancelled) setTargets({ functions: [], teams: [] })
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, needsLc, lcId])

  const target = useMemo(() => (choice ? choiceTarget(choice, person) : null), [choice, person])

  useEffect(() => {
    if (!target) return
    let cancelled = false
    api.getGoals(target).then(
      (next) => {
        if (cancelled) return
        setSheet(next)
        setDrafts({})
      },
      () => {
        if (cancelled) return
        setSheet(null)
        setRefusedTarget(target)
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, target, reloads])

  // Saved goals by cell key: months (`cellKey`) and weeks' own goals (`weekKey`).
  const saved = useMemo(() => {
    const byKey = new Map<string, number>()
    for (const goal of sheet?.goals ?? []) byKey.set(cellKey(goal.metric, goal.month), goal.value)
    for (const goal of sheet?.weekGoals ?? []) byKey.set(weekKey(goal.metric, goal.week), goal.value)
    return byKey
  }, [sheet])

  const shownMonth = sheet && weekMonth && sheet.months.includes(weekMonth) ? weekMonth : sheet ? openingMonth(sheet.months, today()) : null

  const { changes, weekChanges, errors } = useMemo(() => {
    const found: GoalChange[] = []
    const foundWeeks: WeekGoalChange[] = []
    const problems: Record<string, string> = {}
    if (!sheet) return { changes: found, weekChanges: foundWeeks, errors: problems }
    for (const [key, text] of Object.entries(drafts)) {
      const [metricKey, kind, date] = key.split('|')
      const metric = sheet.metrics.find((m) => m.key === metricKey)
      if (!metric) continue
      const parsed = parseCellInput(text, metric)
      if (!parsed.ok) {
        problems[key] = parsed.error
        continue
      }
      if (parsed.value === (saved.get(key) ?? null)) continue
      if (kind === 'w') foundWeeks.push({ metric: metricKey, week: date, value: parsed.value })
      else found.push({ metric: metricKey, month: date, value: parsed.value, per: 'month' })
    }
    return { changes: found, weekChanges: foundWeeks, errors: problems }
  }, [drafts, sheet, saved])

  const changeCount = changes.length + weekChanges.length
  const dirty = changeCount > 0 || Object.keys(errors).length > 0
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
    <TextField select label="LC" value={lcId ?? ''} onChange={(e) => guard(() => setLcId(e.target.value))} sx={{ minWidth: 200 }}>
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
        <Typography color="text.secondary">Choose an LC to set its goals.</Typography>
      </Stack>
    )
  }
  if (!targets || choice === null) return <CircularProgress aria-label="Loading" />

  const save = async () => {
    if (!target) return
    setSaving(true)
    const result = await api.saveGoals(target, changes, weekChanges)
    setSaving(false)
    if (result.status === 'rejected') {
      setMessage({ severity: 'error', text: result.message })
      return
    }
    setMessage({ severity: 'success', text: 'Saved.' })
    setDrafts({})
    setReloads((n) => n + 1)
  }

  /** What one box holds, and its grey hint. In a week box an empty value means "use
   * the month's goal", so the hint shows that month's share. */
  const cellOf = (metric: GoalMetric, column: Column) => {
    const key = column.kind === 'month' ? cellKey(metric.key, column.key) : weekKey(metric.key, column.key)
    const own = saved.get(key)
    const monthly = column.kind === 'week' && shownMonth ? saved.get(cellKey(metric.key, shownMonth)) : undefined
    const hint = monthly === undefined ? undefined : spread(metric, shownMonth!, monthly)
    return {
      key,
      text: drafts[key] ?? (own === undefined ? '' : String(own)),
      placeholder: hint === undefined ? undefined : String(hint),
      shownValue: own ?? hint,
      hint,
    }
  }

  const columns: Column[] =
    mode === 'month' || !shownMonth
      ? (sheet?.months ?? []).map((month) => ({ key: month, label: monthLabel(month), kind: 'month' }))
      : mondaysOf(shownMonth).map((week) => ({ key: week, label: weekLabel(week), kind: 'week' }))

  const stepMonth = (by: number) =>
    guard(() => {
      if (!sheet || !shownMonth) return
      const next = sheet.months[sheet.months.indexOf(shownMonth) + by]
      if (next) {
        setDrafts({})
        setMessage(null)
        setWeekMonth(next)
      }
    })

  const pickTarget = (next: Choice) =>
    guard(() => {
      setMessage(null)
      setSheet(null)
      setPerson(null)
      setChoice(next)
    })


  return (
    <Stack spacing={2}>
      <Stack direction="row" sx={{ gap: 2, flexWrap: 'wrap', alignItems: 'center' }}>
        {lcPicker}
        <TextField
          select
          label="Goals for"
          value={choice}
          onChange={(e) => pickTarget(e.target.value)}
          sx={{ minWidth: 240 }}
        >
          {targets.functions.map((f) => (
            <MenuItem key={`f${f.functionId}`} value={`function:${f.lcId}:${f.functionId}`}>
              {f.label} (whole function)
            </MenuItem>
          ))}
          {targets.teams.map((t) => (
            <MenuItem key={`t${t.teamId}`} value={`team:${t.lcId}:${t.teamId}`}>
              {t.label} (team)
            </MenuItem>
          ))}
          <MenuItem value={PERSON}>A person…</MenuItem>
        </TextField>
        {sheet && sheet.metrics.length > 0 && (
          <OptionToggleGroup
            value={mode}
            options={[
              { value: 'month', label: 'Per month' },
              { value: 'week', label: 'Per week' },
            ]}
            onChange={(next) =>
              guard(() => {
                setDrafts({})
                setMode(next)
              })
            }
            ariaLabel="Enter goals"
          />
        )}
      </Stack>

      {choice === PERSON && !person && (
        <PersonSearch
          label="Search people"
          onPick={(row, roles) => {
            if (roles[0]) setPerson({ row, role: roles[0] })
          }}
        />
      )}
      {choice === PERSON && person && (
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="h3" component="p">
            {fullName(person.row.firstName, person.row.lastName)}
          </Typography>
          <Typography color="text.secondary">{roleLabel(person.role.position, person.role.function)}</Typography>
          <Chip label="Change person" variant="outlined" onClick={() => guard(() => setPerson(null))} />
        </Stack>
      )}

      {target && !sheet && refusedTarget === target && (
        <Typography color="text.secondary">You can't see or set goals for this.</Typography>
      )}
      {target && !sheet && refusedTarget !== target && <CircularProgress aria-label="Loading goals" />}
      {target && sheet && (
        <>
          {!sheet.canEdit && (
            <Typography color="text.secondary">You can see these goals but not change them.</Typography>
          )}
          {sheet.metrics.length === 0 ? (
            <Typography color="text.secondary">There are no metrics to set goals for here.</Typography>
          ) : (
            <>
              {mode === 'week' && shownMonth && (
                <Stack spacing={1}>
                  <WeekStepper
                    unit="month"
                    rangeLabel={dayjs(shownMonth).format('MMMM YYYY')}
                    onPrevious={() => stepMonth(-1)}
                    onNext={() => stepMonth(1)}
                    onThisWeek={() => stepMonth(sheet.months.indexOf(openingMonth(sheet.months, today())) - sheet.months.indexOf(shownMonth))}
                    atThisWeek={shownMonth === openingMonth(sheet.months, today())}
                    canPrevious={sheet.months.indexOf(shownMonth) > 0}
                    canNext={sheet.months.indexOf(shownMonth) < sheet.months.length - 1}
                  />
                  <Typography color="text.secondary" sx={{ maxWidth: '70ch' }}>
                    A week with no goal of its own uses the month's goal, spread over the month (the grey
                    number). Type a number to set a goal for that week only; 0 means no goal that week. The
                    month's goal doesn't change.
                  </Typography>
                </Stack>
              )}
              <Box
                role="region"
                aria-label={mode === 'month' ? 'Goals by month' : 'Goals by week'}
                tabIndex={0}
                sx={scrollRegion}
              >
                <Table size="small" stickyHeader data-cell-grid sx={compactCells}>
                  <TableHead>
                    <TableRow>
                      <TableCell component="th" scope="col" sx={cornerCell}>
                        Metric
                      </TableCell>
                      {columns.map((column) => (
                        <TableCell key={column.key} component="th" scope="col" align="center" sx={{ whiteSpace: 'nowrap' }}>
                          {column.label}
                        </TableCell>
                      ))}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {sheet.metrics.map((metric, metricIndex) => {
                      const ownedElsewhere = !metric.owned
                      const owner = `Owned by ${metric.ownerLabel ?? 'another function'}`
                      return (
                        <TableRow key={metric.key}>
                          <TableCell component="th" scope="row" sx={firstColumn}>
                            <MetricName label={metric.label}>
                              {ownedElsewhere && (
                                <Typography variant="body2" color="text.secondary">
                                  {owner}
                                </Typography>
                              )}
                            </MetricName>
                          </TableCell>
                          {columns.map((column, columnIndex) => {
                            const cell = cellOf(metric, column)
                            const boxLabel = `${metric.label}, ${column.kind === 'week' ? 'week ' : ''}${column.label}`
                            return (
                              <TableCell key={column.key} align="center">
                                {!sheet.canEdit || ownedElsewhere ? (
                                  <ReadOnlyCell
                                    value={cell.shownValue}
                                    label={boxLabel}
                                    reason={ownedElsewhere ? owner : "You can't change these goals."}
                                  />
                                ) : (
                                  <NumberCell
                                    value={cell.text}
                                    onChange={(text) => {
                                      setMessage(null)
                                      setDrafts((current) => ({ ...current, [cell.key]: text }))
                                    }}
                                    label={boxLabel}
                                    error={errors[cell.key] ?? null}
                                    note={
                                      column.kind === 'week' && cell.hint !== undefined && cell.text === ''
                                        ? `Empty: uses the month's goal, ${cell.hint} this week`
                                        : undefined
                                    }
                                    placeholder={cell.placeholder}
                                    row={metricIndex}
                                    col={columnIndex}
                                  />
                                )}
                              </TableCell>
                            )
                          })}
                        </TableRow>
                      )
                    })}
                  </TableBody>
                </Table>
              </Box>
            </>
          )}
          <GridLegend emptyMeans="no goal" showLeader={false} />
          {sheet.canEdit && (
            <SaveBar
              dirty={dirty}
              canSave={changeCount > 0 && Object.keys(errors).length === 0}
              saving={saving}
              message={message}
              onSave={save}
            />
          )}
        </>
      )}
      {dialog}
    </Stack>
  )
}
