/**
 * The mock's Tracking and goal methods (§2A.6, MVP step 3), kept apart from
 * `mockApi.ts` because they hold their own in-memory store.
 *
 * Same rules as the backend (`backend/app/repositories/tracking.py` and
 * `reporting.py::save_goals`), simplified where the mock has less data:
 * - a blank cell has no stored value; `null` clears; 0 is a value;
 * - own numbers can change until the end of the month after the week ends; leaders
 *   above the person may change any week;
 * - no week starting more than a day after today;
 * - values follow the metric's min/max, at most 2 decimals;
 * - the mock's metrics have no owners and no import or SONA rows, so nothing is
 *   "owned elsewhere" or locked.
 * The mock keeps one current team per membership, so the team table shows today's
 * team members for any week.
 */
import dayjs from 'dayjs'

import {
  canTrackTarget,
  narrowToMembership,
  outranks,
  scopeCovers,
  widestScope,
  type Actor,
  type TargetRole,
} from '../../auth/permissions'
import { mondaysOf, shiftWeeks, weekLabel, weekOf } from '../../lib/weeks'
import type {
  ActionResult,
  Api,
  GoalChange,
  WeekGoalChange,
  GoalMetric,
  GoalSheet,
  GoalTarget,
  GoalTargets,
  IsoDate,
  Lc,
  Me,
  MyTrackingMembership,
  Position,
  TeamSaveResult,
  TeamWeek,
  TeamWeekChange,
  TrackableTeam,
  TrackingCellChange,
  TrackingGrid,
  TrackingLockReason,
  TrackingMetric,
  TrackingWeek,
} from '../types'
import { PERMISSION_MATRIX, TEAMS, type DbAttribute, type DbMembership, type MockDb } from './seed'

type TrackingMethods = Pick<
  Api,
  | 'getTrackingGrid'
  | 'saveTracking'
  | 'listTrackableTeams'
  | 'listMyTrackingMemberships'
  | 'getTeamWeek'
  | 'saveTeamWeek'
  | 'getGoalTargets'
  | 'getGoals'
  | 'saveGoals'
>

export interface MockTrackingDeps {
  db: MockDb
  attributes: () => DbAttribute[]
  functions: () => { id: number; key: string; label: string; active: boolean }[]
  lcOf: (id: string) => Lc
  today: () => IsoDate
  wait: () => Promise<void>
  requireActor: () => { me: Me; actor: Actor }
  targetOf: (m: DbMembership) => TargetRole
  positionLabel: (key: string) => string
  personName: (personId: string) => string
  /** Any position: `scopeCovers` needs a target role but doesn't read its position. */
  memberPosition: () => Position
}

const ISO = 'YYYY-MM-DD'
const VALUE_LIMIT = 9_999_999_999.99
const PRESIDENT_FUNCTION_KEY = 'president'

interface StoredCell {
  value: number
  source: 'self' | 'leader'
}

/** Own numbers close at the end of the month after the week ends (Tech Lead, 2026-12-28). */
export function ownEditDeadline(weekStart: IsoDate): IsoDate {
  const weekEnd = dayjs(weekStart).add(6, 'day')
  return weekEnd.add(1, 'month').endOf('month').format(ISO)
}

function metricProblem(metric: TrackingMetric, value: number): string | null {
  if ((metric.min !== null && value < metric.min) || (metric.max !== null && value > metric.max)) {
    if (metric.min !== null && metric.max !== null) {
      return `${metric.label}: enter a number from ${metric.min} to ${metric.max}.`
    }
    return metric.min !== null
      ? `${metric.label}: enter a number of ${metric.min} or more.`
      : `${metric.label}: enter a number of ${metric.max} or less.`
  }
  if (Math.abs(value) > VALUE_LIMIT) return `${metric.label}: that number is too large.`
  if (Math.round(value * 100) / 100 !== value) return `${metric.label}: use at most 2 decimal places.`
  return null
}

export function createMockTracking(deps: MockTrackingDeps): TrackingMethods {
  const cells = new Map<string, StoredCell>()
  const goals = new Map<string, number>()
  // Goals for one specific week, keyed like `goals` but by the week's Monday.
  const weekGoals = new Map<string, number>()
  const cellKey = (membershipId: string, metric: string, week: IsoDate) => `${membershipId}|${metric}|${week}`
  const goalKey = (target: GoalTarget, metric: string, month: IsoDate) =>
    `${target.level}|${goalTargetId(target)}|${metric}|${month}`
  const reject = (message: string) => ({ status: 'rejected' as const, message })
  /** A place in the org (LC, function, team) as a target, for `scopeCovers`. */
  const place = (lcId: string, functionKey: string | null, teamId: string | null): TargetRole => ({
    personId: '',
    position: deps.memberPosition(),
    lcId,
    functionKey,
    teamId,
  })

  function goalTargetId(target: GoalTarget): string {
    if (target.level === 'function') return `${target.lcId}/${target.functionId}`
    if (target.level === 'team') return target.teamId
    return target.membershipId
  }

  /** Headings for the mock's placeholder metrics, so mock mode shows grouping. */
  const MOCK_CATEGORIES: Record<string, string> = {
    ol_signups: 'Outreach',
    ep_interviews: 'Outreach',
    eps_matched: 'Exchange',
  }

  function metricsFor(functionKey: string | null): TrackingMetric[] {
    return deps
      .attributes()
      .filter((a) => a.appliesTo === 'kpi' && a.active && (a.functionKey === null || a.functionKey === functionKey))
      .sort((a, b) => a.label.localeCompare(b.label))
      .map((a) => ({
        key: a.key,
        label: a.label,
        unit: a.unit,
        description: null,
        aggregation: 'sum',
        min: typeof a.validation?.min === 'number' ? a.validation.min : null,
        max: typeof a.validation?.max === 'number' ? a.validation.max : null,
        category: MOCK_CATEGORIES[a.key] ?? null,
      }))
  }

  function access(me: Me, actor: Actor, m: DbMembership): 'self' | 'leader' | null {
    if (m.personId === me.person.id) {
      return widestScope(me.permissions, 'kpi_record', 'create') === null ? null : 'self'
    }
    return canTrackTarget(actor, me.permissions, deps.targetOf(m)) ? 'leader' : null
  }

  const covers = (m: DbMembership, weekStart: IsoDate) =>
    m.startDate <= shiftWeeks(weekStart, 1) && m.endDate >= weekStart

  function weekOpen(how: 'self' | 'leader', m: DbMembership, weekStart: IsoDate): boolean {
    const latest = dayjs(deps.today()).add(1, 'day').format(ISO)
    if (weekStart > latest || !covers(m, weekStart)) return false
    return how === 'leader' || deps.today() <= ownEditDeadline(weekStart)
  }

  /** Why a week can't be changed, the same reasons the backend sends. */
  function lockReason(how: 'self' | 'leader', m: DbMembership, weekStart: IsoDate): TrackingLockReason | null {
    if (weekStart > dayjs(deps.today()).add(1, 'day').format(ISO)) return 'not_started'
    if (!covers(m, weekStart)) return 'outside_membership'
    if (how === 'self' && deps.today() > ownEditDeadline(weekStart)) return 'closed'
    return null
  }

  function trackingWeek(start: IsoDate, editable: boolean, reason: TrackingLockReason | null = null): TrackingWeek {
    return { start, end: dayjs(start).add(6, 'day').format(ISO), label: weekLabel(start), editable, lockReason: reason }
  }

  function weeklyGoal(m: DbMembership, metric: TrackingMetric, weekStart: IsoDate): number | null {
    const month = dayjs(weekStart).startOf('month').format(ISO)
    // A week's own goal replaces the month's spread-out figure (Tech Lead, 2026-12-29).
    const ownWeek = weekGoals.get(`member|${m.id}|${metric.key}|${weekStart}`)
    if (ownWeek !== undefined) return ownWeek
    const monthly = goals.get(`member|${m.id}|${metric.key}|${month}`)
    if (monthly === undefined) return null
    if (metric.aggregation !== 'sum') return monthly
    return Math.round(((monthly * 7) / dayjs(weekStart).daysInMonth()) * 100) / 100
  }

  /** Checks and applies one membership's changes; returns a refusal message or null. */
  function saveFor(me: Me, actor: Actor, m: DbMembership, changes: TrackingCellChange[]): string | null {
    const how = access(me, actor, m)
    if (how === null) return "You can't record numbers for this person."
    const metrics = metricsFor(m.functionKey)
    for (const change of changes) {
      if (weekOf(change.week) !== change.week) return 'Pick a week that starts on a Monday.'
      const metric = metrics.find((x) => x.key === change.metric)
      if (!metric) return `Unknown metric: ${change.metric}.`
      if (!weekOpen(how, m, change.week)) {
        return how === 'self' && deps.today() > ownEditDeadline(change.week)
          ? `The week of ${weekLabel(change.week)} closed for changes. Ask your team leader or VP to change it.`
          : `You can't enter numbers for the week of ${weekLabel(change.week)}.`
      }
      if (change.value !== null) {
        const problem = metricProblem(metric, change.value)
        if (problem) return problem
      }
    }
    for (const change of changes) {
      const key = cellKey(m.id, change.metric, change.week)
      if (change.value === null) cells.delete(key)
      else cells.set(key, { value: change.value, source: how })
    }
    return null
  }

  /** Does one of the actor's memberships hold a `<resource>:create` grant that reaches
   * this place? Each grant is checked against the membership holding it, like the
   * backend's `grant_covers`: a TL who is also a plain Member of another team can't
   * open that other team. */
  function grantReaches(actor: Actor, resource: 'kpi_record' | 'kpi_goal' | 'function_goal', target: TargetRole) {
    return actor.memberships.some((m) =>
      PERMISSION_MATRIX.some(
        (grant) =>
          grant.positionKey === m.position.key &&
          grant.resource === resource &&
          grant.action === 'create' &&
          scopeCovers(grant.scope, narrowToMembership(actor, m.id), target),
      ),
    )
  }

  function teamsInScope(me: Me, actor: Actor, resource: 'kpi_record' | 'kpi_goal', lcId?: string) {
    const scope = widestScope(me.permissions, resource, 'create')
    if (scope === null || scope === 'own') return []
    if (scope === 'all' && !lcId) return []
    return TEAMS.filter(
      (team) =>
        (!lcId || team.lcId === lcId) && grantReaches(actor, resource, place(team.lcId, team.functionKey, team.id)),
    )
  }

  function monthsOfTerm(): IsoDate[] {
    // LC terms: 1 Dec – 31 May and 1 Jun – 30 Nov (MVP section 11).
    const t = dayjs(deps.today())
    const month = t.month() // 0 = January
    const start =
      month === 11 ? t.startOf('month')
      : month < 5 ? t.subtract(1, 'year').month(11).startOf('month')
      : t.month(5).startOf('month')
    return Array.from({ length: 6 }, (_, i) => start.add(i, 'month').format(ISO))
  }

  function goalFunctionKey(target: GoalTarget): string | null {
    if (target.level === 'function') {
      return deps.functions().find((f) => String(f.id) === target.functionId)?.key ?? null
    }
    if (target.level === 'team') return TEAMS.find((t) => t.id === target.teamId)?.functionKey ?? null
    return deps.db.memberships.find((m) => m.id === target.membershipId)?.functionKey ?? null
  }

  function canSetGoal(me: Me, actor: Actor, target: GoalTarget): boolean {
    if (target.level === 'function') {
      return grantReaches(actor, 'function_goal', place(target.lcId, goalFunctionKey(target), null))
    }
    if (target.level === 'team') {
      return teamsInScope(me, actor, 'kpi_goal', target.lcId).some((t) => t.id === target.teamId)
    }
    const m = deps.db.memberships.find((x) => x.id === target.membershipId)
    if (!m || m.personId === me.person.id) return false
    const role = deps.targetOf(m)
    return grantReaches(actor, 'kpi_goal', role) && outranks(actor, role.position)
  }

  return {
    async getTrackingGrid(membershipId, end, weeks = 6) {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      const m = deps.db.memberships.find((x) => x.id === membershipId)
      const how = m ? access(me, actor, m) : null
      if (!m || how === null) throw new Error('Not found')
      const last = weekOf(end ?? deps.today())
      const starts = Array.from({ length: weeks }, (_, i) => shiftWeeks(last, i - (weeks - 1)))
      const metrics = metricsFor(m.functionKey)
      const grid: TrackingGrid = {
        membershipId: m.id,
        access: how,
        metrics,
        weeks: starts.map((start) => trackingWeek(start, weekOpen(how, m, start), lockReason(how, m, start))),
        cells: [],
        weeklyGoals: [],
      }
      for (const start of starts) {
        for (const metric of metrics) {
          const cell = cells.get(cellKey(m.id, metric.key, start))
          if (cell) grid.cells.push({ metric: metric.key, week: start, ...cell, locked: false })
          const goal = weeklyGoal(m, metric, start)
          if (goal !== null) grid.weeklyGoals.push({ metric: metric.key, week: start, value: goal })
        }
      }
      return grid
    },

    async saveTracking(membershipId, changes): Promise<ActionResult> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      const m = deps.db.memberships.find((x) => x.id === membershipId)
      if (!m) return reject("You can't record numbers for this person.")
      const problem = saveFor(me, actor, m, changes)
      return problem ? reject(problem) : { status: 'ok' }
    },

    async listMyTrackingMemberships(): Promise<MyTrackingMembership[]> {
      await deps.wait()
      const { me } = deps.requireActor()
      const today = deps.today()
      return deps.db.memberships
        .filter((m) => m.personId === me.person.id && m.startDate <= today)
        .filter((m) => m.endDate >= today || today <= ownEditDeadline(weekOf(m.endDate)))
        .sort((a, b) => b.startDate.localeCompare(a.startDate))
        .map((m) => ({
          id: m.id,
          positionLabel: deps.positionLabel(m.positionKey),
          functionLabel: deps.functions().find((f) => f.key === m.functionKey)?.label ?? null,
          lcName: deps.lcOf(m.lcId).name,
          startDate: m.startDate,
          endDate: m.endDate,
          isPrimary: false,
          ended: m.endDate < today,
        }))
    },

    async listTrackableTeams(lcId): Promise<TrackableTeam[]> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      return teamsInScope(me, actor, 'kpi_record', lcId).map((team) => ({
        teamId: team.id,
        name: team.name,
        functionLabel: deps.functions().find((f) => f.key === team.functionKey)?.label ?? team.functionKey,
        lcShortCode: deps.lcOf(team.lcId).name,
      }))
    },

    async getTeamWeek(teamId, week): Promise<TeamWeek> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      const team = teamsInScope(me, actor, 'kpi_record', TEAMS.find((t) => t.id === teamId)?.lcId).find(
        (t) => t.id === teamId,
      )
      if (!team) throw new Error('Not found')
      const start = weekOf(week)
      const metrics = metricsFor(team.functionKey)
      const rows = deps.db.memberships
        .filter((m) => m.teamId === team.id && covers(m, start))
        .flatMap((m) => {
          const how = access(me, actor, m)
          if (how === null) return []
          const values: Record<string, number> = {}
          for (const metric of metrics) {
            const cell = cells.get(cellKey(m.id, metric.key, start))
            if (cell) values[metric.key] = cell.value
          }
          return [
            {
              membershipId: m.id,
              name: deps.personName(m.personId),
              positionLabel: deps.positionLabel(m.positionKey),
              access: how,
              editable: weekOpen(how, m, start),
              cells: values,
              lockedMetrics: [],
            },
          ]
        })
      return {
        teamId: team.id,
        teamName: team.name,
        week: trackingWeek(start, rows.some((r) => r.editable)),
        metrics,
        rows,
      }
    },

    async saveTeamWeek(teamId, week, rows: TeamWeekChange[]): Promise<TeamSaveResult> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      const start = weekOf(week)
      const snapshot = new Map(cells)
      for (const row of rows) {
        const m = deps.db.memberships.find((x) => x.id === row.membershipId)
        if (!m || m.teamId !== teamId || !covers(m, start)) {
          cells.clear()
          snapshot.forEach((v, k) => cells.set(k, v))
          return { status: 'rejected', message: "This person isn't on the team that week.", membershipId: row.membershipId }
        }
        const changes = Object.entries(row.values).map(([metric, value]) => ({ week: start, metric, value }))
        const problem = saveFor(me, actor, m, changes)
        if (problem) {
          cells.clear()
          snapshot.forEach((v, k) => cells.set(k, v))
          return { status: 'rejected', message: problem, membershipId: row.membershipId }
        }
      }
      return { status: 'ok' }
    },

    async getGoalTargets(lcId): Promise<GoalTargets> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      const lcIds = lcId ? [lcId] : [...new Set(actor.memberships.map((m) => m.lc.id))]
      const functions = lcIds.flatMap((id) =>
        deps
          .functions()
          .filter((f) => f.active && f.key !== PRESIDENT_FUNCTION_KEY)
          .filter((f) => canSetGoal(me, actor, { level: 'function', lcId: id, functionId: String(f.id) }))
          .map((f) => ({ lcId: id, functionId: String(f.id), label: f.label })),
      )
      const teams = lcIds.flatMap((id) =>
        teamsInScope(me, actor, 'kpi_goal', id).map((t) => ({ lcId: t.lcId, teamId: t.id, label: t.name })),
      )
      return { functions, teams }
    },

    async getGoals(target): Promise<GoalSheet> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      const canEdit = canSetGoal(me, actor, target)
      const own =
        target.level === 'member' &&
        deps.db.memberships.find((m) => m.id === target.membershipId)?.personId === me.person.id
      if (!canEdit && !own) throw new Error('Not found')
      const months = monthsOfTerm()
      const metrics: GoalMetric[] = metricsFor(goalFunctionKey(target)).map((m) => ({
        key: m.key,
        label: m.label,
        unit: m.unit,
        aggregation: m.aggregation,
        min: m.min,
        max: m.max,
        category: m.category,
        owned: true,
        ownerLabel: null,
      }))
      const sheetGoals = months.flatMap((month) =>
        metrics.flatMap((metric) => {
          const value = goals.get(goalKey(target, metric.key, month))
          return value === undefined ? [] : [{ metric: metric.key, month, value }]
        }),
      )
      const sheetWeekGoals = months.flatMap((month) =>
        mondaysOf(month).flatMap((week) =>
          metrics.flatMap((metric) => {
            const value = weekGoals.get(goalKey(target, metric.key, week))
            return value === undefined ? [] : [{ metric: metric.key, week, value }]
          }),
        ),
      )
      return { level: target.level, metrics, months, goals: sheetGoals, weekGoals: sheetWeekGoals, canEdit }
    },

    async saveGoals(target, changes: GoalChange[], weekChanges: WeekGoalChange[] = []): Promise<ActionResult> {
      await deps.wait()
      const { me, actor } = deps.requireActor()
      if (!canSetGoal(me, actor, target)) return reject("You can't set goals for this.")
      const metrics = metricsFor(goalFunctionKey(target))
      const planned: [string, number | null][] = []
      for (const change of changes) {
        const metric = metrics.find((m) => m.key === change.metric)
        if (!metric) return reject(`Unknown metric: ${change.metric}.`)
        const month = dayjs(change.month).startOf('month').format(ISO)
        if (change.value === null || change.value === 0) {
          planned.push([goalKey(target, metric.key, month), null])
          continue
        }
        let value = change.value
        if (change.per === 'week') {
          if (metric.aggregation !== 'sum') {
            return reject(`${metric.label} is averaged or a latest value: set its goal per month.`)
          }
          value = Math.round(((value * dayjs(month).daysInMonth()) / 7) * 100) / 100
        }
        const problem = metricProblem(metric, value)
        if (problem) return reject(problem.replace('enter a number', 'a goal must be'))
        planned.push([goalKey(target, metric.key, month), value])
      }
      const plannedWeeks: [string, number | null][] = []
      for (const change of weekChanges) {
        const metric = metrics.find((m) => m.key === change.metric)
        if (!metric) return reject(`Unknown metric: ${change.metric}.`)
        if (weekOf(change.week) !== change.week) return reject('A week goal is for a week starting on a Monday.')
        if (change.value !== null) {
          if (!Number.isInteger(change.value)) return reject(`${metric.label}: enter a whole number.`)
          const problem = metricProblem(metric, change.value)
          if (problem) return reject(problem.replace('enter a number', 'a goal must be'))
        }
        plannedWeeks.push([goalKey(target, metric.key, change.week), change.value])
      }
      for (const [key, value] of planned) {
        if (value === null) goals.delete(key)
        else goals.set(key, value)
      }
      // 0 is kept for a week: "no goal this week". Only null removes it.
      for (const [key, value] of plannedWeeks) {
        if (value === null) weekGoals.delete(key)
        else weekGoals.set(key, value)
      }
      return { status: 'ok' }
    },
  }
}
