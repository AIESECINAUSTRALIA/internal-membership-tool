/**
 * What Home's metric picker offers (docs/home-page.md): first a function, then one of that
 * function's metrics, in groups.
 *
 * Everything comes from the Data page's report, so the picker lists exactly the metrics the
 * person can see, and nothing extra is fetched.
 *
 * - A function's metrics are its tracked ones (its productivity table) plus the EXPA and
 *   SONA numbers the catalog links to it (`functionKeys` on each performance line). EOIs
 *   and Opens are linked to every exchange function and to Marketing, so they show under each.
 * - Groups are the catalog's categories (Outreach, Social, Exchange, Process times…).
 * - Exchange runs in funnel order (EOIs → Opens → Applications → … → Completed), with each
 *   "broken" number right after its stage. Process times run in the order of the process.
 * - Inside a product's own function the product is dropped from the name ("Applications"
 *   under oGV), since the function already says it. Elsewhere, such as under Marketing, the
 *   full name stays ("oGV Applications"). The closed field and the chart keep the full name.
 */
import type { ChartGroup, GvaLine, GvaReport } from '../api/types'

export interface MetricOption {
  line: GvaLine
  /** The group heading in the list. */
  group: string
  /** The name in the list; may be shorter than `line.label` (see above). */
  name: string
}

export interface FunctionChoice {
  functionKey: string
  label: string
  /** The metric the chart opens on for this function, if it has one. */
  homeMetricKey: string | null
  /** Which metrics may share a chart with this function's; null: only its own. */
  chartGroup: ChartGroup | null
  metrics: MetricOption[]
}

const EXCHANGE = 'Exchange'
const PROCESS_TIMES = 'Process times'

// The exchange funnel, top to bottom (the `expa_<product>_<stage>` key's end).
const FUNNEL = [
  'eoi',
  'open',
  'applied',
  'accepted',
  'approved',
  'approval_broken',
  'realised',
  'realisation_broken',
  'finished',
  'completed',
]
const TIMES = ['pt_open_app', 'pt_app_acc', 'pt_acc_apd']

// The short forms people search by (APL is what EXPA's own reports call applications).
const ABBREVIATIONS: Record<string, string> = { applied: 'APL', accepted: 'ACC', approved: 'APD', realised: 'RE' }

const PRODUCTS = ['ogv', 'ogta', 'ogte', 'ogx']

/** An EXPA key's product ("ogv") and stage ("applied"); `expa_eoi` has no product. */
function expaParts(metricKey: string): { product: string | null; stage: string } | null {
  const match = /^expa_(?:(ogv|ogta|ogte|ogx)_)?(.+)$/.exec(metricKey)
  if (!match) return null
  return { product: match[1] ?? null, stage: match[2] }
}

/** Where a metric sits inside its group: funnel or process order, else as the report has it. */
function stageOrder(line: GvaLine): number {
  const parts = expaParts(line.metricKey)
  if (!parts) return 0
  const at = [...FUNNEL, ...TIMES].indexOf(parts.stage)
  return at === -1 ? 0 : at
}

/** The name in the list: the product dropped inside its own function, "Process Time" in its group. */
function shortName(line: GvaLine, functionKey: string, group: string): string {
  const parts = expaParts(line.metricKey)
  let name = line.label
  // "expa_ogv_open" counts opens for every product (the key predates the split), so its
  // label has no product to drop.
  if (parts?.product && parts.product === functionKey && PRODUCTS.includes(functionKey)) {
    name = name.replace(/^o(GV|GTa|GTe|GX)\s+/, '')
  }
  if (group === PROCESS_TIMES) name = name.replace(/^Process Time\s+/, '')
  return name
}

function optionsFor(lines: GvaLine[], functionKey: string): MetricOption[] {
  const options = lines.map((line) => {
    const group = line.category ?? 'Other'
    return { line, group, name: shortName(line, functionKey, group) }
  })
  // Groups keep the order they first appear in (the report's own: categories A–Z for
  // tracked metrics, then EXPA). Exchange and Process times go last, in that order.
  const rank = (group: string) => (group === EXCHANGE ? 1 : group === PROCESS_TIMES ? 2 : 0)
  const firstSeen = [...new Set(options.map((o) => o.group))]
  return options
    .map((option, index) => ({ option, index }))
    .sort(
      (a, b) =>
        rank(a.option.group) - rank(b.option.group) ||
        firstSeen.indexOf(a.option.group) - firstSeen.indexOf(b.option.group) ||
        stageOrder(a.option.line) - stageOrder(b.option.line) ||
        a.index - b.index,
    )
    .map(({ option }) => option)
}

/** The functions to pick from, each with its metrics; functions with none are left out. */
export function functionChoices(report: GvaReport): FunctionChoice[] {
  return report.productivity
    .map((group) => {
      const tracked = group.lines
      const performance = report.performance.filter((line) => line.functionKeys.includes(group.functionKey))
      const seen = new Set<string>()
      const lines = [...tracked, ...performance].filter((line) => {
        if (seen.has(line.metricKey)) return false
        seen.add(line.metricKey)
        return true
      })
      return {
        functionKey: group.functionKey,
        label: group.label,
        homeMetricKey: group.homeMetricKey,
        chartGroup: group.chartGroup,
        metrics: optionsFor(lines, group.functionKey),
      }
    })
    .filter((choice) => choice.metrics.length > 0)
}

/**
 * Whether a metric matches what was typed: every word must appear in its name, its full
 * name, its group or its abbreviation (APL, ACC, APD, RE). Case doesn't matter.
 */
export function matchesSearch(option: MetricOption, text: string): boolean {
  const stage = expaParts(option.line.metricKey)?.stage
  const haystack = [option.name, option.line.label, option.group, stage ? (ABBREVIATIONS[stage] ?? '') : '']
    .join(' ')
    .toLowerCase()
  return text
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word))
}

// --- Comparing metrics on one chart -------------------------------------------------
//
// Home and the Data page can draw several metrics on one chart, on one y-axis
// (docs/data-page.md, "Comparing metrics"; Tech Lead, 2026-12-31). The rules:
// - only metrics in the same unit (counts with counts, never days or NPS with counts);
// - Exchange and Partnerships are separate sales funnels and never share a chart;
//   Marketing (`joinsAny`) may join either; exchange functions may join each other;
// - a function with no chart group compares only within itself;
// - at most 8 metrics, enough for the whole exchange funnel.

/** One metric on the chart, and the function it was picked under (for its chart group). */
export interface ChartPick {
  functionKey: string
  metricKey: string
}

/** A metric that could be added to the chart, or why it can't. */
export interface CompareOption extends MetricOption {
  functionKey: string
  functionLabel: string
  /** Why it can't be added (shown in the list), or null when it can. */
  disabledReason: string | null
}

export const MAX_CHART_METRICS = 8

// The funnel's 8 stages (EOIs and Opens come before it, but 10 lines is too many).
const FUNNEL_STAGES = FUNNEL.slice(FUNNEL.indexOf('applied'))

const groupName = (group: ChartGroup) => group.key.charAt(0).toUpperCase() + group.key.slice(1)

function findPick(choices: FunctionChoice[], pick: ChartPick) {
  const choice = choices.find((c) => c.functionKey === pick.functionKey)
  const option = choice?.metrics.find((m) => m.line.metricKey === pick.metricKey)
  return choice && option ? { choice, option } : null
}

/** Why `candidate` can't join the metrics already picked, or null when it can. */
function refusal(choices: FunctionChoice[], picks: ChartPick[], candidate: ChartPick): string | null {
  if (picks.some((p) => p.metricKey === candidate.metricKey)) return 'Already on the chart'
  if (picks.length >= MAX_CHART_METRICS) return `Up to ${MAX_CHART_METRICS} metrics`
  const added = findPick(choices, candidate)
  const first = picks.length ? findPick(choices, picks[0]) : null
  if (!added) return 'Not in this view'
  if (!first) return null
  if ((added.option.line.unit ?? '') !== (first.option.line.unit ?? '')) {
    return `Different unit (${added.option.line.unit ?? 'no unit'})`
  }
  // A metric counts as the function it belongs to, not the heading it was picked under:
  // oGV Applications listed under Marketing is still Exchange (`pickFor`). Otherwise picking
  // it under Marketing would let it join a Partnerships chart.
  const homeOf = (p: ChartPick) => findPick(choices, pickFor(choices, p.metricKey) ?? p)?.choice ?? findPick(choices, p)!.choice
  const all = [...picks.map(homeOf), homeOf(candidate)]
  if (all.some((c) => c.chartGroup === null)) {
    return all.every((c) => c.functionKey === all[0].functionKey) ? null : 'Only compares within its own function'
  }
  // Marketing joins anything; what's left must be one sales funnel.
  const funnels = [...new Map(all.filter((c) => !c.chartGroup!.joinsAny).map((c) => [c.chartGroup!.key, c.chartGroup!])).values()]
  if (funnels.length > 1) {
    const [a, b] = funnels
    return `${groupName(a)} and ${groupName(b)} can't be compared`
  }
  return null
}

/**
 * Every metric in the view that could be added to a chart showing `picks`, listed under
 * its function, each with the reason it can't be added (or null).
 */
export function compareCandidates(choices: FunctionChoice[], picks: ChartPick[]): CompareOption[] {
  return choices.flatMap((choice) =>
    choice.metrics.map((option) => ({
      ...option,
      functionKey: choice.functionKey,
      functionLabel: choice.label,
      disabledReason: refusal(choices, picks, { functionKey: choice.functionKey, metricKey: option.line.metricKey }),
    })),
  )
}

/**
 * The picks that still fit, in order: after the view, month or main metric changes, a
 * pick may be gone from the report or no longer allowed with the first. Those drop out.
 */
export function keepAllowed(choices: FunctionChoice[], picks: ChartPick[]): ChartPick[] {
  const kept: ChartPick[] = []
  for (const pick of picks) {
    if (findPick(choices, pick) && refusal(choices, kept, pick) === null) kept.push(pick)
  }
  return kept
}

/** An exchange product's 8 funnel stages, in order, when the view has all of them; else []. */
export function funnelPicks(choices: FunctionChoice[], functionKey: string): ChartPick[] {
  const choice = choices.find((c) => c.functionKey === functionKey)
  if (!choice || !PRODUCTS.includes(functionKey)) return []
  const picks = FUNNEL_STAGES.map((stage) => ({ functionKey, metricKey: `expa_${functionKey}_${stage}` }))
  return picks.every((p) => choice.metrics.some((m) => m.line.metricKey === p.metricKey)) ? picks : []
}

/**
 * Each charted metric's colour slot (0–7, an index into the theme's `palette.chart`).
 * A metric keeps its slot while it stays on the chart, and a new one takes the lowest free
 * slot, so removing a line never repaints the others (colour follows the metric).
 */
export function chartSlots(metricKeys: string[], previous: ReadonlyMap<string, number>): Map<string, number> {
  const slots = new Map<string, number>()
  for (const key of metricKeys) {
    const kept = previous.get(key)
    if (kept !== undefined) slots.set(key, kept)
  }
  for (const key of metricKeys) {
    if (slots.has(key)) continue
    const used = new Set(slots.values())
    let free = 0
    while (used.has(free)) free++
    slots.set(key, free)
  }
  // In the order given, so the legend follows the picks.
  return new Map(metricKeys.map((key) => [key, slots.get(key)!]))
}

/**
 * Which function a metric selected by key alone (the Data page's tables) counts as, for
 * the comparison rules: a sales-funnel function before Marketing, so "oGV Applications"
 * (linked to both oGV and Marketing) counts as Exchange. Null when the view lacks it.
 */
export function pickFor(choices: FunctionChoice[], metricKey: string): ChartPick | null {
  const having = choices.filter((c) => c.metrics.some((m) => m.line.metricKey === metricKey))
  const preferred = having.find((c) => c.chartGroup && !c.chartGroup.joinsAny) ?? having[0]
  return preferred ? { functionKey: preferred.functionKey, metricKey } : null
}
