/**
 * Made-up goal-vs-actual numbers for the Data page in mock mode (MVP step 5).
 *
 * The same shapes the backend returns (`docs/data-page.md`), built from the mock's
 * LCs, teams and memberships, so every level (Australia → LC → function → team →
 * member) can be opened and drilled into. Numbers are deterministic: the same view,
 * metric and range always give the same values, so tests and screenshots are stable.
 * They mean nothing; the real rules live in the backend.
 */

import dayjs from 'dayjs'

import type {
  ChartGroup,
  ExchangePeople,
  GvaBreakdown,
  GvaBreakdownRow,
  GvaGroup,
  GvaLevel,
  GvaLine,
  GvaReport,
  GvaSeries,
  GvaTarget,
  GvaView,
  IsoDate,
  Lc,
  Scope,
  Team,
} from '../types'

/** What the mock knows about the organisation, passed in by `mockApi.ts`. */
export interface MockWorld {
  lcs: Lc[]
  functions: { key: string; label: string }[]
  teams: Team[]
  /** Memberships active today. */
  members: { membershipId: string; name: string; lcId: string; functionKey: string | null; teamId: string | null }[]
}

/** Who is looking: their widest Data page scope and where they sit. */
export interface MockViewer {
  scope: Scope | null
  /** Their active memberships: everyone may open their own member view (Home, step 7). */
  membershipIds: string[]
  lcId: string | null
  functionKey: string | null
  teamId: string | null
}

const EXCHANGE = ['ogv', 'ogta', 'ogte', 'ogx']

/** A few tracked metrics per function. `ec_booked` never has a goal, to show "–". */
function trackedMetrics(functionKey: string): [string, string][] {
  if (EXCHANGE.includes(functionKey)) {
    return [
      ['initial_contact', 'Initial Contact'],
      ['final_contact', 'Final Contact'],
      ['ec_booked', 'EC Booked'],
      ['ec_sat', 'EC Sat'],
    ]
  }
  if (functionKey === 'bnm') {
    return [
      ['accounts_engaged', 'Accounts Engaged'],
      ['posts_created', 'Posts Created'],
    ]
  }
  return [['meetings_held', 'Meetings Held']]
}

/** Each function's Home chart metric, copied from `HOME_DEFAULTS` in the backend's
 * `seed_metrics.py` for the functions the mock knows. */
const MOCK_HOME_DEFAULTS: Record<string, string> = {
  ogv: 'ec_sat', ogta: 'ec_sat', ogte: 'ec_sat', ogx: 'ec_sat',
  bnm: 'accounts_engaged',
}

/** EXPA and SONA numbers belong to the LC: a team or member view has none. */
function isPerformance(metricKey: string): boolean {
  return metricKey.startsWith('expa_')
}

/** As the backend: a team or member view refuses EXPA numbers in its chart and breakdown. */
function refusePerformance(target: GvaTarget, metricKey: string): void {
  if ((target.level === 'team' || target.level === 'member') && isPerformance(metricKey)) {
    throw new Error('There is no such metric for this view.')
  }
}

/** Each function's chart group, as migration 0011 seeds it (docs/data-page.md). */
export function mockChartGroup(functionKey: string): ChartGroup | null {
  if (['ogx', 'ogv', 'ogta', 'ogte'].includes(functionKey)) return { key: 'exchange', joinsAny: false }
  if (['bd', 'er', 'ewa'].includes(functionKey)) return { key: 'partnerships', joinsAny: false }
  if (['bnm', 'mac', 'mkt', 'events', 'pm', 'dm'].includes(functionKey)) return { key: 'marketing', joinsAny: true }
  return null
}

/** Each mock metric's catalog heading, as `CATEGORIES` in the backend's `seed_metrics.py`. */
function categoryOf(metricKey: string): string {
  if (['accounts_engaged', 'posts_created'].includes(metricKey)) return 'Social'
  if (metricKey === 'meetings_held') return 'Partners'
  return 'Outreach'
}

/** A number from 0 to 1 that depends only on the text: the same input, the same number. */
function noise(text: string): number {
  let hash = 2166136261
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return ((hash >>> 0) % 1000) / 1000
}

const LEVEL_SIZE: Record<GvaLevel, number> = { australia: 8, lc: 3, function: 1, team: 0.5, no_team: 0.3, member: 0.15 }

function round2(value: number): number {
  return Math.round(value * 100) / 100
}

function makeLine(
  target: GvaTarget,
  key: string,
  label: string,
  start: IsoDate,
  end: IsoDate,
  options: {
    lowerIsBetter?: boolean
    aggregation?: GvaLine['aggregation']
    noGoal?: boolean
    unit?: string
    category?: string
    functionKeys?: string[]
  } = {},
): GvaLine {
  const days = dayjs(end).diff(dayjs(start), 'day') + 1
  const seed = `${target.level}|${target.lcId}|${target.functionId}|${target.teamId}|${target.membershipId}|${key}`
  const averaged = options.aggregation === 'average'
  const scale = averaged ? 1 : LEVEL_SIZE[target.level] * (days / 30)
  const goal = options.noGoal ? null : Math.round((averaged ? 10 : 20) * scale * (0.8 + noise(seed) * 0.4))
  const actual = round2((goal ?? 15 * scale) * (0.5 + noise(`${seed}|a`) * 0.8))
  const gva = goal !== null && goal > 0 ? round2(actual / goal) : null
  return {
    metricKey: key,
    label,
    unit: options.unit ?? 'count',
    aggregation: options.aggregation ?? 'sum',
    lowerIsBetter: options.lowerIsBetter ?? false,
    goal,
    actual,
    gva,
    gap: goal !== null ? round2(actual - goal) : null,
    category: options.category ?? null,
    functionKeys: options.functionKeys ?? [],
  }
}

function functionLabel(world: MockWorld, key: string): string {
  return world.functions.find((f) => f.key === key)?.label ?? key
}

/** A view's target with its name, as the backend would send it. */
function targetOf(world: MockWorld, view: Required<Pick<GvaView, 'level'>> & GvaView): GvaTarget {
  const base = { lcId: null, functionId: null, teamId: null, membershipId: null }
  switch (view.level) {
    case 'australia':
      return { ...base, level: 'australia', label: 'Australia' }
    case 'lc':
      return { ...base, level: 'lc', lcId: view.lcId!, label: world.lcs.find((l) => l.id === view.lcId)?.name ?? '' }
    case 'function':
      return { ...base, level: 'function', lcId: view.lcId!, functionId: view.functionId!, label: functionLabel(world, view.functionId!) }
    case 'team':
      return { ...base, level: 'team', teamId: view.teamId!, label: world.teams.find((t) => t.id === view.teamId)?.name ?? '' }
    default:
      return {
        ...base,
        level: 'member',
        membershipId: view.membershipId!,
        label: world.members.find((m) => m.membershipId === view.membershipId)?.name ?? '',
      }
  }
}

/** The LC and function a target sits in (ids in the mock use the function key). */
function placeOf(world: MockWorld, target: GvaTarget): { lcId: string | null; functionKey: string | null } {
  if (target.level === 'team') {
    const team = world.teams.find((t) => t.id === target.teamId)
    return { lcId: team?.lcId ?? null, functionKey: team?.functionKey ?? null }
  }
  if (target.level === 'member') {
    const m = world.members.find((x) => x.membershipId === target.membershipId)
    return { lcId: m?.lcId ?? null, functionKey: m?.functionKey ?? null }
  }
  return { lcId: target.lcId, functionKey: target.functionId }
}

function canView(world: MockWorld, viewer: MockViewer, target: GvaTarget): boolean {
  if (target.level === 'member' && viewer.membershipIds.includes(target.membershipId ?? '')) return true
  if (viewer.scope === 'all') return true
  if (target.level === 'australia') return false
  const place = placeOf(world, target)
  if (viewer.scope === 'lc') return place.lcId === viewer.lcId
  if (viewer.scope === 'function') {
    return target.level !== 'lc' && place.lcId === viewer.lcId && place.functionKey === viewer.functionKey
  }
  return false
}

/** The view the page opens on for this viewer, or null if they have no Data page. */
export function mockDefaultView(viewer: MockViewer): GvaView | null {
  if (viewer.scope === 'all') return { level: 'australia' }
  if (viewer.scope === 'lc' && viewer.lcId) return { level: 'lc', lcId: viewer.lcId }
  if (viewer.scope === 'function' && viewer.lcId && viewer.functionKey) {
    return { level: 'function', lcId: viewer.lcId, functionId: viewer.functionKey }
  }
  return null
}

function resolve(world: MockWorld, viewer: MockViewer, view: GvaView): GvaTarget {
  const chosen = view.level ? view : mockDefaultView(viewer)
  if (!chosen?.level) throw new Error("You can't view these numbers.")
  const target = targetOf(world, { ...chosen, level: chosen.level })
  if (!canView(world, viewer, target)) throw new Error("You can't view these numbers.")
  return target
}

function functionsOf(world: MockWorld, target: GvaTarget): string[] {
  if (target.level === 'australia' || target.level === 'lc') {
    const keys = world.members
      .filter((m) => m.functionKey && m.functionKey !== 'president' && (target.level === 'australia' || m.lcId === target.lcId))
      .map((m) => m.functionKey!)
    return [...new Set(keys)].sort((a, b) => functionLabel(world, a).localeCompare(functionLabel(world, b)))
  }
  const place = placeOf(world, target)
  return place.functionKey ? [place.functionKey] : []
}

function performanceLines(target: GvaTarget, functions: string[], start: IsoDate, end: IsoDate): GvaLine[] {
  if (!['australia', 'lc', 'function'].includes(target.level)) return []
  const lines: GvaLine[] = []
  for (const key of functions.filter((f) => EXCHANGE.includes(f))) {
    const product = key === 'ogv' ? 'oGV' : key === 'ogx' ? 'oGX' : key === 'ogta' ? 'oGTa' : 'oGTe'
    // The catalog's 8 funnel stages (seed_metrics.FUNNEL_STAGES); fewer broken is better.
    for (const [stage, label] of [
      ['applied', 'Applications'],
      ['accepted', 'Accepted'],
      ['approved', 'Approved'],
      ['approval_broken', 'Approvals Broken'],
      ['realised', 'Realised'],
      ['realisation_broken', 'Realisations Broken'],
      ['finished', 'Finished'],
      ['completed', 'Completed'],
    ]) {
      lines.push(
        makeLine(target, `expa_${key}_${stage}`, `${product} ${label}`, start, end, {
          category: 'Exchange',
          functionKeys: [key],
          lowerIsBetter: stage.endsWith('_broken'),
        }),
      )
    }
    lines.push(
      makeLine(target, `expa_${key}_pt_open_app`, `${product} Process Time Open→App`, start, end, {
        lowerIsBetter: true,
        aggregation: 'average',
        unit: 'days',
        category: 'Process times',
        functionKeys: [key],
      }),
    )
  }
  return lines
}

function pathOf(world: MockWorld, viewer: MockViewer, target: GvaTarget): GvaTarget[] {
  const place = placeOf(world, target)
  const chain: GvaTarget[] = [targetOf(world, { level: 'australia' })]
  if (target.level !== 'australia' && place.lcId) {
    chain.push(targetOf(world, { level: 'lc', lcId: place.lcId }))
    if (target.level !== 'lc' && place.functionKey) {
      chain.push(targetOf(world, { level: 'function', lcId: place.lcId, functionId: place.functionKey }))
    }
    const teamId = target.level === 'team' ? target.teamId : world.members.find((m) => m.membershipId === target.membershipId)?.teamId
    if ((target.level === 'team' || target.level === 'member') && teamId) chain.push(targetOf(world, { level: 'team', teamId }))
    if (target.level === 'member') chain.push(target)
  }
  return chain.filter((t) => canView(world, viewer, t))
}

export function mockGvaReport(world: MockWorld, viewer: MockViewer, view: GvaView, start: IsoDate, end: IsoDate): GvaReport {
  const target = resolve(world, viewer, view)
  const functions = functionsOf(world, target)
  const productivity: GvaGroup[] = functions.map((key) => {
    const lines = trackedMetrics(key).map(([metric, label]) =>
      makeLine(target, metric, label, start, end, { noGoal: metric === 'ec_booked', category: categoryOf(metric) }),
    )
    const ratios = lines.filter((l) => !l.lowerIsBetter && l.gva !== null).map((l) => l.gva!)
    const score = ratios.length ? round2(ratios.reduce((a, b) => a + b, 0) / ratios.length) : null
    return {
      functionId: key,
      functionKey: key,
      label: functionLabel(world, key),
      score,
      lines,
      homeMetricKey: MOCK_HOME_DEFAULTS[key] ?? null,
      chartGroup: mockChartGroup(key),
    }
  })
  const performance = performanceLines(target, functions, start, end)
  return {
    start,
    end,
    target,
    path: pathOf(world, viewer, target),
    productivity,
    performance,
    conversions: performance.length
      ? [
          { product: 'ogv', fromStage: 'applied', toStage: 'accepted', rate: 0.45 },
          { product: 'ogv', fromStage: 'accepted', toStage: 'approved', rate: 0.6 },
        ]
      : [],
    lastSyncedAt: `${end}T06:00:00Z`,
    homeMetricKey: homeMetricOf(world, target),
  }
}

/** As the backend's `home_metric_key`: one function's default, none for LC and Australia. */
function homeMetricOf(world: MockWorld, target: GvaTarget): string | null {
  if (target.level === 'australia' || target.level === 'lc') return null
  const functionKey = placeOf(world, target).functionKey
  return functionKey ? (MOCK_HOME_DEFAULTS[functionKey] ?? null) : null
}

function lineFor(target: GvaTarget, metricKey: string, start: IsoDate, end: IsoDate): GvaLine {
  const isTime = metricKey.includes('_pt_')
  const label = metricKey.replace(/_/g, ' ')
  return makeLine(target, metricKey, label, start, end, {
    lowerIsBetter: isTime,
    aggregation: isTime ? 'average' : 'sum',
    noGoal: metricKey === 'ec_booked',
  })
}

export function mockGvaBreakdown(
  world: MockWorld,
  viewer: MockViewer,
  view: GvaView,
  metricKey: string,
  start: IsoDate,
  end: IsoDate,
): GvaBreakdown {
  const target = resolve(world, viewer, view)
  refusePerformance(target, metricKey)
  const place = placeOf(world, target)
  const row = (child: GvaTarget | null, values: GvaTarget, headcount: number): GvaBreakdownRow => {
    const line = lineFor(values, metricKey, start, end)
    return { target: child, label: values.label, headcount, goal: line.goal, actual: line.actual, gva: line.gva, gap: line.gap }
  }
  const performance = isPerformance(metricKey)
  let level: GvaBreakdown['level'] = 'none'
  let rows: GvaBreakdownRow[] = []
  if (target.level === 'australia') {
    level = 'lc'
    rows = world.lcs
      .filter((lc) => lc.type === 'lc')
      .map((lc) => {
        const t = targetOf(world, { level: 'lc', lcId: lc.id })
        return row(t, t, world.members.filter((m) => m.lcId === lc.id).length)
      })
  } else if (performance) {
    level = target.level === 'lc' ? 'function' : target.level === 'function' ? 'team' : 'none'
  } else if (target.level === 'lc') {
    level = 'function'
    rows = functionsOf(world, target).map((key) => {
      const t = targetOf(world, { level: 'function', lcId: target.lcId!, functionId: key })
      return row(t, t, world.members.filter((m) => m.lcId === target.lcId && m.functionKey === key).length)
    })
  } else if (target.level === 'function') {
    level = 'team'
    const teams = world.teams.filter((t) => t.lcId === place.lcId && t.functionKey === place.functionKey)
    rows = teams.map((team) => {
      const t = targetOf(world, { level: 'team', teamId: team.id })
      return row(t, t, world.members.filter((m) => m.teamId === team.id).length)
    })
    const teamless = world.members.filter((m) => m.lcId === place.lcId && m.functionKey === place.functionKey && !m.teamId)
    if (teamless.length) {
      const values: GvaTarget = { ...target, level: 'no_team', label: 'Not in a team' }
      rows.push(row(null, values, teamless.length))
    }
  } else if (target.level === 'team') {
    level = 'member'
    rows = world.members
      .filter((m) => m.teamId === target.teamId)
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((m) => {
        const t = targetOf(world, { level: 'member', membershipId: m.membershipId })
        return row(t, t, 1)
      })
  }
  return { level, metric: lineFor(target, metricKey, start, end), rows }
}

export function mockGvaSeries(
  world: MockWorld,
  viewer: MockViewer,
  view: GvaView,
  metricKey: string,
  start: IsoDate,
  end: IsoDate,
  grain?: 'month',
): GvaSeries {
  const target = resolve(world, viewer, view)
  refusePerformance(target, metricKey)
  // Month by month when asked (Home's chart), or for numbers only known per month.
  const monthly = grain === 'month' || metricKey.includes('_pt_') || metricKey === 'expa_eoi'
  const points = []
  let cursor = monthly ? dayjs(start).startOf('month') : dayjs(start).subtract((dayjs(start).day() + 6) % 7, 'day')
  while (!cursor.isAfter(dayjs(end))) {
    const next = monthly ? cursor.endOf('month') : cursor.add(6, 'day')
    const from = cursor.isBefore(dayjs(start)) ? start : cursor.format('YYYY-MM-DD')
    const to = next.isAfter(dayjs(end)) ? end : next.format('YYYY-MM-DD')
    const line = lineFor(target, metricKey, from, to)
    points.push({ start: from, end: to, actual: line.actual, goal: line.goal })
    cursor = monthly ? cursor.add(1, 'month').startOf('month') : cursor.add(7, 'day')
  }
  return { grain: monthly ? 'month' : 'week', points }
}

export function mockExchangePeople(world: MockWorld, start: IsoDate, end: IsoDate): ExchangePeople {
  const offices = [{ id: 'lc-mc', name: 'Australia', isAustralia: true }, ...world.lcs.filter((l) => l.type === 'lc')]
  return {
    start,
    end,
    fetchedAt: `${end}T06:00:00Z`,
    offices: offices.map((office) => ({
      lcId: office.id,
      name: office.name,
      isAustralia: 'isAustralia' in office,
      people: ['GV', 'GTa', 'GTe'].flatMap((product) =>
        ['applied', 'accepted', 'approved', 'realised'].map((stage) => ({
          product,
          stage,
          people: Math.round(noise(`${office.id}|${product}|${stage}|${start}|${end}`) * 10),
        })),
      ),
    })),
  }
}
