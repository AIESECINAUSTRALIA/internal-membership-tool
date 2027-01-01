/**
 * Domain types and the API contract.
 *
 * WHY THIS FILE EXISTS
 * The backend schema is behind the spec (docs/data-model.md, "Known differences"),
 * so the frontend does NOT import backend models. Everything the UI knows about the
 * server is described here, and everything the UI asks of the server goes through the
 * single `Api` interface at the bottom of this file.
 *
 * Today `Api` is implemented by `api/mock/mockApi.ts`. When the real backend is ready,
 * write an `Api` implementation that calls it and change the one line in `api/index.ts`.
 * No page or component talks to `fetch` directly.
 *
 * Shapes follow the spec: positions/functions (§2), permissions (§3.1), membership
 * summary (§2A.5), profile (§2A.9).
 */

// ---------------------------------------------------------------------------
// Lookups (data, not code: an admin can add a function or reorder ranks, §1.5)
// ---------------------------------------------------------------------------

/** Whether a position/LC belongs to a Local Committee or to the national MC (§3.6). */
export type Level = 'lc' | 'mc'

/** Which team/function/all-of-Australia chart a position sees on the homepage. */
export type ChartScope = 'team' | 'function' | 'all'

export interface Position {
  key: string
  label: string
  level: Level
  /** A HIGHER number is a HIGHER position (§2, §3.4). */
  rank: number
  /** President exception (§3.4): may add another holder of the same position. */
  canAddSameRank: boolean
  /**
   * LCP and MCP. Presidents have no function (Tech Lead, 2026-12-24): their
   * membership's function is null, and forms show no Function field for them.
   */
  presidential: boolean
  /** Frontend assumption: which default chart the homepage shows (spec §12 #12). */
  homeChartScope: ChartScope
  /** True when a person in this position belongs to a specific team (§3.4). */
  holdsTeam: boolean
}

export interface FunctionDef {
  key: string
  label: string
  active: boolean
  /** True only for the "President" lookup row. No membership holds it: presidents
   * have no function (see `Position.presidential`), so forms never offer it. */
  presidentOnly: boolean
}

export interface FunctionRef {
  key: string
  label: string
}

export interface Lc {
  id: string
  /** Short display name, e.g. "USYD". The MC is a row with type 'mc' (spec §0.5). */
  name: string
  type: Level
  /** Australian state or territory, e.g. "NSW". Drives members' timezone (§4.1). The MC has none. */
  state: string | null
  /** Inactive LCs keep their history but are not offered when adding members (§1.5). */
  active: boolean
}

export interface Term {
  id: string
  /** e.g. "26.2" (§5.3) */
  name: string
  startDate: string
  endDate: string
}

export interface Team {
  id: string
  name: string
  lcId: string
  functionKey: string
  /** Who currently leads it, resolved for display where the mock/backend resolves it
   * (Add-Member's team picker) — undefined where not resolved (e.g. Move-to-team's
   * `teamOptions`, which doesn't need it). Null means no leader is currently assigned. */
  leader?: { membershipId: string; name: string } | null
}

/** Everything the Add member form needs to build its choices. */
export interface ReferenceData {
  lcs: Lc[]
  positions: Position[]
  functions: FunctionDef[]
  terms: Term[]
  teams: Team[]
}

// ---------------------------------------------------------------------------
// Permissions (§3.1). Resolved on the server (§3.2) and delivered read-only.
// ---------------------------------------------------------------------------

/** Ordered narrowest to widest in `auth/permissions.ts` (SCOPE_ORDER). */
export type Scope = 'own' | 'team' | 'function' | 'lc' | 'all'

export type Action = 'view' | 'create' | 'edit' | 'delete' | 'export' | 'manage'

export interface Permission {
  /** e.g. 'membership', 'team_member', 'kpi_record'. A string because it is data. */
  resource: string
  action: Action
  scope: Scope
}

// ---------------------------------------------------------------------------
// "me": the signed-in person (§2A.9)
// ---------------------------------------------------------------------------

/** ISO calendar date, "YYYY-MM-DD". Compares correctly as a plain string. */
export type IsoDate = string

export type CustomFieldValue = string | number | boolean | null

/** A person-level custom field (§4.2, `attribute.applies_to = 'person'`) plus its value. */
export interface CustomField {
  key: string
  label: string
  dataType: 'text' | 'number' | 'date' | 'boolean' | 'enum'
  enumOptions?: string[]
  value: CustomFieldValue
}

/** One row of the person's own position history (§2A.9). */
export interface MembershipView {
  id: string
  position: Position
  function: FunctionRef | null
  lc: Lc
  /** Current team, if any. Needed for `team` scope checks. */
  team: { id: string; name: string } | null
  startDate: IsoDate
  endDate: IsoDate | null
  /** The person's main membership: Tracking opens on it first (§2A.6). Optional, so
   * mock data that doesn't set it reads as "not primary". */
  isPrimary?: boolean
}

export interface Me {
  person: {
    id: string
    firstName: string
    lastName: string
    /** Shown on Profile only. Never shown on the Membership summary (§2A.5). */
    email: string
  }
  /** ACTIVE memberships only: the ones that grant access (§3.2). Empty means not
   * allocated (§9). The full history is `getMyMembershipHistory`. */
  memberships: MembershipView[]
  /** Every grant, already resolved by the server (§3.2). */
  permissions: Permission[]
}

// ---------------------------------------------------------------------------
// Membership summary (§2A.5)
// ---------------------------------------------------------------------------

/**
 * One position-function pair of a person. Carries only what the UI needs to decide
 * which actions to offer. NO email and no dates: the summary shows names, roles and
 * LC only (§2A.5).
 */
export interface MemberRole {
  membershipId: string
  position: Position
  function: FunctionRef | null
  teamId: string | null
}

export interface MemberSummaryRow {
  personId: string
  firstName: string
  lastName: string
  lc: Lc
  /** A person with several functions appears once, with every pair (§2A.5). */
  roles: MemberRole[]
}

export type MemberSortField = 'firstName' | 'lastName' | 'lc' | 'position'

export interface MemberQuery {
  search: string
  sort: { field: MemberSortField; direction: 'asc' | 'desc' } | null
  /** Zero-based. */
  page: number
  pageSize: number
  /** MC users can filter by LC (§2A.5). Null means all LCs in the viewer's scope. */
  lcId: string | null
}

export interface Page<T> {
  rows: T[]
  total: number
}

export interface AddMemberInput {
  /** The AIESEC email identifies the person (§2A.5). */
  email: string
  /** Only needed when no one has this email yet. */
  firstName?: string
  lastName?: string
  /** Which of the actor's own active memberships this request is acting under. Omit to
   * use their default (`actingMembership`'s own choice) — only meaningful when the
   * actor holds more than one membership of the same position. */
  membershipId?: string
  lcId: string
  positionKey: string
  /** null for an LCP or MCP: presidents have no function. */
  functionKey: string | null
  /** Required when the chosen position holds a team (`Position.holdsTeam`) and the
   * actor isn't already fixed to one team-scope team. */
  teamId?: string
  startDate: IsoDate
  endDate: IsoDate
  termId?: string
  /** Set after the user confirms the "existing email" dialog. */
  confirmedExisting?: boolean
}

export type AddMemberResult =
  /** No one has this email: ask for first and last name, then send again. */
  | { status: 'needs_name' }
  /** Someone has this email: ask the user to confirm, then send again with `confirmedExisting`. */
  | { status: 'confirm_existing' }
  | { status: 'created' }
  | { status: 'rejected'; message: string }

export type ActionResult = { status: 'ok' } | { status: 'rejected'; message: string }

/** One row of the state → timezone lookup (§4.1). */
export interface StateTimezone {
  state: string
  timezone: string
}

export interface CreateLcInput {
  name: string
  state: string | null
}

/** Only the fields present are changed. There is no delete: "inactive" is the soft delete. */
export interface UpdateLcInput {
  name?: string
  state?: string
  active?: boolean
}

/** What a merge changed. KPI records are not moved: they stay with the membership they
 * were logged against, so they keep counting towards the source LC. */
export interface MergeLcSummary {
  membershipsMoved: number
  futureMembershipsRepointed: number
  teamsCreated: number
  teamsReused: number
  leadersNotCarried: number
}

export type MergeLcResult =
  | { status: 'ok'; summary: MergeLcSummary }
  | { status: 'rejected'; message: string }

/** What an `attribute` catalog row describes (§4.2): a KPI, or a custom field on a
 * person or on a membership. One table, so the Admin console shows them on one screen. */
export type AttributeAppliesTo = 'kpi' | 'person' | 'membership'

export type AttributeDataType = CustomField['dataType']

/** `attribute.validation`, applied when a value is written. `min`/`max` are numbers on
 * number attributes and ISO dates on date attributes; `regex` is for text only. */
export interface AttributeValidation {
  required?: boolean
  min?: number | IsoDate
  max?: number | IsoDate
  regex?: string
}

/** One row of the attribute catalog, as the Admin console sees it. */
export interface CatalogAttribute {
  id: string
  /** Stable machine name code refers to, e.g. `ol_signups`. Fixed once created. */
  key: string
  label: string
  /** Fixed once created: it decides which table holds the values. */
  appliesTo: AttributeAppliesTo
  /** KPIs are always 'number'. Locked once `inUse`. */
  dataType: AttributeDataType
  /** Display unit for numbers, e.g. "count" or "AUD". */
  unit: string | null
  /** The allowed choices, only when `dataType` is 'enum'. */
  enumOptions: string[] | null
  validation: AttributeValidation | null
  /** Set when the attribute only applies to one function. Null means every function. */
  functionKey: string | null
  /** Inactive (retired) attributes keep their values but take no new ones. */
  active: boolean
  /** True once any value has been recorded against it. */
  inUse: boolean
}

export type CreateAttributeInput = Omit<CatalogAttribute, 'id' | 'active' | 'inUse'>

/** Only the fields present are changed. `key` and `appliesTo` can't be. There is no
 * delete: `active: false` is the soft delete. */
export type UpdateAttributeInput = Partial<
  Pick<CatalogAttribute, 'label' | 'dataType' | 'unit' | 'enumOptions' | 'validation' | 'functionKey' | 'active'>
>

/** What the Manage membership panel shows about one membership (team + term). */
export interface MembershipDetail {
  membershipId: string
  personName: string
  position: Position
  function: FunctionRef | null
  lc: Lc
  startDate: IsoDate
  endDate: IsoDate | null
  currentTeam: { id: string; name: string } | null
  /** Teams this person could move to, already limited to the viewer's scope. */
  teamOptions: Team[]
  /** Whether the viewer may use "Edit details" on this membership (LCVP and above, §2A.5). */
  canEditDetails: boolean
  /** What "Edit details" may offer: positions below the viewer, functions in their
   * reach. Both empty when `canEditDetails` is false. The server still checks each choice. */
  editOptions: { positions: KeyLabel[]; functions: KeyLabel[] }
}

export interface KeyLabel {
  key: string
  label: string
}

/** "Edit details" (§2A.5): fields left out stay as they are. */
export interface CorrectDetailsInput {
  positionKey?: string
  functionKey?: string
  startDate?: IsoDate
  endDate?: IsoDate
}

// ---------------------------------------------------------------------------
// Homepage (§2A.4)
// ---------------------------------------------------------------------------

// Home reads the Data page's endpoints (`getGva`, `getGvaSeries`): docs/home-page.md.

// ---------------------------------------------------------------------------
// Admin console (§2A.2, §1.5). Separate area, own sign-in, gated on `admin_console`.
// LCs reuse `ReferenceData.lcs`; People has no other screen to read from, so it gets
// its own query/row shape, no email exposed anywhere else in the app (§2A.5).
// ---------------------------------------------------------------------------

/** One row of the admin Positions screen. Carries the full set of editable fields
 * (rank, level, canAddSameRank) that the main-app `Position` type omits. */
export interface AdminPositionRow {
  id: number
  key: string
  label: string
  level: Level | null
  rank: number | null
  canAddSameRank: boolean
  active: boolean
}

/** Level and rank are required: every position belongs to an LC or the MC (§3.6),
 * and the hierarchy rule (§3.4) needs a rank. */
export interface CreatePositionInput {
  label: string
  level: Level
  rank: number
  canAddSameRank?: boolean
}

/** Only present fields are changed. Level and rank can be changed but not cleared. */
export interface UpdatePositionInput {
  label?: string
  level?: Level
  rank?: number
  canAddSameRank?: boolean
  active?: boolean
}

/** One row of the admin Functions screen. */
export interface AdminFunctionRow {
  id: number
  key: string
  label: string
  active: boolean
}

export interface CreateFunctionInput {
  label: string
}

/** Only present fields are changed. */
export interface UpdateFunctionInput {
  label?: string
  active?: boolean
}

/** One row of the admin People screen. Unlike `MemberSummaryRow`, this DOES carry
 * email (§1.5 "identified by AIESEC email") and includes people with no current
 * membership, since deactivating or fixing a past record is the point of the screen. */
export interface AdminPersonRow {
  id: string
  firstName: string
  lastName: string
  email: string
  /** Has at least one currently active membership (mirrors `hasActiveMembership`). */
  active: boolean
  /** 'inactive' = deactivated on the Admin console: they can't sign in (DEV-47). */
  status: PersonStatus
  /** Linked to an EXPA account (they have signed in with EXPA). Never the EXPA id itself. */
  expaLinked: boolean
}

/** `person.status` (docs/data-model.md). Anonymised people never appear on the screen. */
export type PersonStatus = 'active' | 'alumnus' | 'inactive'

/** Add person, and Edit person (where every field is optional). */
export interface AdminPersonInput {
  firstName: string
  lastName: string
  email: string
}

/** One of a person's memberships, past, current or future, on the admin Memberships
 * screen (§2A.2). */
export interface AdminMembershipRow {
  id: string
  lc: { id: string; name: string; type: Level }
  position: { key: string; label: string } | null
  function: FunctionRef | null
  termName: string | null
  /** The team it is (or was last) in, for display. */
  teamName: string | null
  startDate: IsoDate
  endDate: IsoDate | null
  /** Active today. */
  current: boolean
}

/** Assign a membership. Another LC than their current one makes it a transfer (§5.1). */
export interface AssignMembershipInput {
  lcId: string
  positionKey: string
  functionKey: string | null
  startDate: IsoDate
  endDate: IsoDate
}

/** Correct a mistake. A field left out is unchanged; `functionKey: null` removes it. */
export interface CorrectMembershipInput {
  positionKey?: string
  functionKey?: string | null
  startDate?: IsoDate
  endDate?: IsoDate
}

export interface AdminPersonQuery {
  search: string
  /** Zero-based. */
  page: number
  pageSize: number
}

/** Someone the local dev sign-in can sign in as (GET /api/v1/auth/dev-personas). */
export interface DevPersona {
  email: string
  fullName: string
  /** Ready-to-show labels, e.g. "LC Vice President · oGV · Melbourne Uni". */
  memberships: string[]
}

// ---------------------------------------------------------------------------
// Tracking and goals (§2A.6, MVP step 3; docs/design/tracking-and-goals.md)
// ---------------------------------------------------------------------------

/** One metric a person tracks, with its own limits so a cell can be checked as it's
 * typed (counts: min 0; NPS: -100 to 100). The server checks again on save. */
export interface TrackingMetric {
  key: string
  label: string
  unit: string | null
  description: string | null
  aggregation: 'sum' | 'average' | 'latest'
  min: number | null
  max: number | null
  /** The heading it's grouped under, e.g. "Events"; null = none (shown under "Other"). */
  category?: string | null
}

/** A Monday-to-Sunday week. */
export interface TrackingWeek {
  /** The Monday. */
  start: IsoDate
  /** The Sunday. */
  end: IsoDate
  /** e.g. "14–20 Dec 2026". */
  label: string
  /** May the signed-in person enter numbers for this week? */
  editable: boolean
  /** Why not, as the server decided it. Null or missing when editable. */
  lockReason?: TrackingLockReason | null
}

export type TrackingLockReason = 'not_started' | 'outside_membership' | 'closed' | 'no_permission'

export type TrackingSource = 'self' | 'leader' | 'import' | 'system'

export interface TrackingCell {
  metric: string
  week: IsoDate
  value: number
  source: TrackingSource
  /** Came from an import or SONA: shown, never changed in Tracking. */
  locked: boolean
}

/** One membership's scorecard: metrics × weeks. A cell missing from `cells` is blank,
 * meaning "not reported" (never 0). */
export interface TrackingGrid {
  membershipId: string
  access: 'self' | 'leader'
  metrics: TrackingMetric[]
  weeks: TrackingWeek[]
  cells: TrackingCell[]
  /** The member's own goal for each week, where one is set. */
  weeklyGoals: { metric: string; week: IsoDate; value: number }[]
}

/** One changed cell. `value: null` clears it. */
export interface TrackingCellChange {
  week: IsoDate
  metric: string
  value: number | null
}

/** One of your own memberships offered in My tracking: active, or ended recently enough
 * that its last weeks can still be changed (a renewal leaves the old one open until the
 * end of the following month; Tech Lead, 2026-12-29). */
export interface MyTrackingMembership {
  id: string
  positionLabel: string
  functionLabel: string | null
  lcName: string
  startDate: IsoDate
  endDate: IsoDate | null
  isPrimary: boolean
  ended: boolean
}

export interface TrackableTeam {
  teamId: string
  name: string
  functionLabel: string
  lcShortCode: string | null
}

export interface TeamWeekRow {
  membershipId: string
  name: string
  positionLabel: string
  access: 'self' | 'leader'
  editable: boolean
  /** metric key -> value; a missing key is blank. */
  cells: Record<string, number>
  lockedMetrics: string[]
}

/** A team's numbers for one week: people × metrics. */
export interface TeamWeek {
  teamId: string
  teamName: string
  week: TrackingWeek
  metrics: TrackingMetric[]
  rows: TeamWeekRow[]
}

/** One changed row of the team table. `null` clears a cell. */
export interface TeamWeekChange {
  membershipId: string
  values: Record<string, number | null>
}

/** A refused team save names the row (by membership id) so the table can point at it. */
export type TeamSaveResult =
  | { status: 'ok' }
  | { status: 'rejected'; message: string; membershipId: string | null }

/** Whose goal: a function of an LC, a team, or one membership. */
export type GoalTarget =
  | { level: 'function'; lcId: string; functionId: string }
  | { level: 'team'; lcId: string; teamId: string }
  | { level: 'member'; lcId: string; membershipId: string }

/** What the signed-in person may set goals for. People are picked with the Track
 * someone search instead. */
export interface GoalTargets {
  functions: { lcId: string; functionId: string; label: string }[]
  teams: { lcId: string; teamId: string; label: string }[]
}

export interface GoalMetric {
  key: string
  label: string
  unit: string | null
  aggregation: 'sum' | 'average' | 'latest'
  min: number | null
  max: number | null
  /** The heading it's grouped under, e.g. "Events"; null = none (shown under "Other"). */
  category?: string | null
  /** False for a function that doesn't own this number: only the owner's goal counts. */
  owned: boolean
  ownerLabel: string | null
}

/** One target's goals by month, at exactly its level. */
export interface GoalSheet {
  level: GoalTarget['level']
  metrics: GoalMetric[]
  /** The 1st of each month shown. */
  months: IsoDate[]
  goals: { metric: string; month: IsoDate; value: number }[]
  /** Goals set for one specific week (its Monday), for weeks whose Monday is in
   * `months`. Each replaces the month's spread-out figure for that week only. */
  weekGoals: { metric: string; week: IsoDate; value: number }[]
  canEdit: boolean
}

/** One changed goal. `value` null or 0 removes it; `per: 'week'` is converted to a
 * monthly goal (count metrics only). */
export interface GoalChange {
  metric: string
  month: IsoDate
  value: number | null
  per: 'month' | 'week'
}

/** One changed week goal. `week` is the Monday. `value` null removes it (the week goes
 * back to the month's goal); 0 is kept and means "no goal this week". */
export interface WeekGoalChange {
  metric: string
  week: IsoDate
  value: number | null
}

// ---------------------------------------------------------------------------
// The one interface every page uses
// ---------------------------------------------------------------------------

export interface Api {
  // Session
  /** The signed-in person, or null when signed out or the session expired. */
  getMe(): Promise<Me | null>
  /** 'expa' for real sign-in (api/expaSession.ts); 'dev' for the local dev sign-in
   * (api/devSession.ts); unset means the development placeholder (the mock). The
   * sign-in page shows the matching buttons (§2A.3). */
  readonly signInMethod?: 'mock' | 'expa' | 'dev'
  /** Leaves the app to sign out of EXPA itself; EXPA then sends the browser back.
   * Call `signOut` first to end our own session. Only set for real sign-in. */
  signOutOfExpa?(): void
  /** Mock: signs in as a persona. EXPA: leaves for EXPA's sign-in page (§2A.3, §9).
   * Dev: signs in as the seeded person with this email (`asEmail` is required). */
  signIn(asEmail?: string): Promise<void>
  /** Dev sign-in only: who you can sign in as. */
  listDevPersonas?(): Promise<DevPersona[]>
  signOut(): Promise<void>
  /** Calls `listener` whenever the signed-in identity may have changed outside the app's
   * own signIn/signOut (e.g. an API call finding the session expired). Returns
   * an unsubscribe function. Optional: the mock has no outside changes. */
  onSessionChange?(listener: () => void): () => void

  // Profile
  /** Your own person-level custom fields and their values (§2A.9). Separate from `getMe`
   * so a failure here never blocks sign-in. */
  getMyCustomFields(): Promise<CustomField[]>
  /** Every membership you have held, past, current and future, newest first (§2A.9).
   * Display only: access comes from `Me.memberships`. */
  getMyMembershipHistory(): Promise<MembershipView[]>
  /** Person-level custom fields only. Names, email, membership and dates are locked (§2A.9).
   * Returns the fields as saved. Throws when the server rejects the values. */
  updateMyCustomFields(values: Record<string, CustomFieldValue>): Promise<CustomField[]>

  // Membership summary
  getReferenceData(): Promise<ReferenceData>
  listMembers(query: MemberQuery): Promise<Page<MemberSummaryRow>>
  addMember(input: AddMemberInput): Promise<AddMemberResult>
  getMembershipDetail(membershipId: string): Promise<MembershipDetail>
  extendTerm(membershipId: string, newEndDate: IsoDate): Promise<ActionResult>
  moveToTeam(membershipId: string, teamId: string): Promise<ActionResult>
  /** "Edit details": fix a mistake in position, function or dates (§2A.5). */
  correctMemberDetails(membershipId: string, changes: CorrectDetailsInput): Promise<ActionResult>

  // Tracking (§2A.6). Reads throw when the membership or team can't be seen; writes
  // never throw, a failure comes back as a rejection.
  /** `weeks` weeks (default 6) ending with the week holding `end` (default today). */
  getTrackingGrid(membershipId: string, end?: IsoDate, weeks?: number): Promise<TrackingGrid>
  /** Save only the changed cells, all or nothing. */
  saveTracking(membershipId: string, changes: TrackingCellChange[]): Promise<ActionResult>
  /** Teams whose numbers you may enter. MC users pass an LC. */
  listTrackableTeams(lcId?: string): Promise<TrackableTeam[]>
  /** Your own memberships for My tracking, including ones that just ended. */
  listMyTrackingMemberships(): Promise<MyTrackingMembership[]>
  /** A team's numbers for the week holding `week`. */
  getTeamWeek(teamId: string, week: IsoDate): Promise<TeamWeek>
  /** Save the changed rows of a team's week, all or nothing. */
  saveTeamWeek(teamId: string, week: IsoDate, rows: TeamWeekChange[]): Promise<TeamSaveResult>

  // Goals (MVP section 11)
  getGoalTargets(lcId?: string): Promise<GoalTargets>
  /** Default range: the current term. */
  getGoals(target: GoalTarget, start?: IsoDate, end?: IsoDate): Promise<GoalSheet>
  saveGoals(target: GoalTarget, changes: GoalChange[], weekChanges?: WeekGoalChange[]): Promise<ActionResult>

  // Data page: goal vs actual (MVP step 5, docs/data-page.md). An empty view means
  // "my default view" (MC: Australia, LCP: their LC, LCVP/TL: their function).
  getGva(view: GvaView, start: IsoDate, end: IsoDate): Promise<GvaReport>
  getGvaBreakdown(view: GvaView, metricKey: string, start: IsoDate, end: IsoDate): Promise<GvaBreakdown>
  /** `grain: 'month'` gives month by month for any metric (Home's chart). */
  getGvaSeries(view: GvaView, metricKey: string, start: IsoDate, end: IsoDate, grain?: 'month'): Promise<GvaSeries>
  /** Unique people per product and stage, asked from EXPA live; rejects (503) when EXPA can't answer. */
  getExchangePeople(start: IsoDate, end: IsoDate): Promise<ExchangePeople>

  // Admin console: LCs (§2A.2, §1.5). Each change needs `manage` on `lc`.
  /** Every LC including inactive ones; `getReferenceData()` lists active LCs only. */
  listLcsAdmin(): Promise<Lc[]>
  listStateTimezones(): Promise<StateTimezone[]>
  createLc(input: CreateLcInput): Promise<ActionResult>
  updateLc(lcId: string, changes: UpdateLcInput): Promise<ActionResult>
  /** Merge `sourceId` into `targetId` as of today. History is kept: see MergeLcSummary. */
  mergeLc(sourceId: string, targetId: string): Promise<MergeLcResult>

  // Admin console: People (§2A.2, §1.5). Each change needs `manage` on `person`, and
  // the hierarchy rule (§3.4): you can't edit or deactivate someone who holds a
  // position at or above yours. Nothing is ever deleted (DEV-47).
  listPeopleAdmin(query: AdminPersonQuery): Promise<Page<AdminPersonRow>>
  createPerson(input: AdminPersonInput): Promise<ActionResult>
  updatePerson(personId: string, changes: Partial<AdminPersonInput>): Promise<ActionResult>
  /** Deactivate: they can't sign in and their current memberships end yesterday. */
  deactivatePerson(personId: string): Promise<ActionResult>
  /** Forget the person's EXPA link and sign them out. The next EXPA sign-in with their
   * AIESEC email links again, so to fix a wrong match, correct the email first. */
  unlinkExpa(personId: string): Promise<ActionResult>
  /** Undo a deactivation. Ended memberships stay ended. */
  reactivatePerson(personId: string): Promise<ActionResult>

  // Admin console: Memberships (§2A.2). Each call needs `manage` on `membership`, plus
  // the hierarchy rule (§3.4) and the level-match rule (§3.6) on every write.
  /** Every membership this person has held, newest first. */
  listPersonMemberships(personId: string): Promise<AdminMembershipRow[]>
  assignMembership(personId: string, input: AssignMembershipInput): Promise<ActionResult>
  correctMembership(membershipId: string, changes: CorrectMembershipInput): Promise<ActionResult>
  /** End early. To make a membership longer, correct its end date instead. */
  endMembership(membershipId: string, endDate: IsoDate): Promise<ActionResult>

  // Admin console: Positions & functions (§2A.2, §1.5). Each change needs
  // `manage` on `position` / `function` respectively.
  /** Every position including inactive ones. */
  listPositionsAdmin(): Promise<AdminPositionRow[]>
  createPosition(input: CreatePositionInput): Promise<ActionResult>
  updatePosition(positionId: number, changes: UpdatePositionInput): Promise<ActionResult>
  /** Every function including inactive ones. */
  listFunctionsAdmin(): Promise<AdminFunctionRow[]>
  createFunction(input: CreateFunctionInput): Promise<ActionResult>
  updateFunction(functionId: number, changes: UpdateFunctionInput): Promise<ActionResult>

  // Admin console: Metrics & custom fields (§1.5, §4.2). Each call needs `manage` on
  // `attribute`. The backend takes `function_id`; the real client maps it to `functionKey`.
  /** Every catalog row, including inactive ones (`include_inactive=true` on the backend). */
  listAttributes(): Promise<CatalogAttribute[]>
  createAttribute(input: CreateAttributeInput): Promise<ActionResult>
  updateAttribute(attributeId: string, changes: UpdateAttributeInput): Promise<ActionResult>
}

// ---------------------------------------------------------------------------
// Data page: goal vs actual (MVP step 5, docs/data-page.md)
// ---------------------------------------------------------------------------

/** A level on the Data page. `no_team` is only a breakdown row ("Not in a team"). */
export type GvaLevel = 'australia' | 'lc' | 'function' | 'team' | 'no_team' | 'member'

/** Which view to open: a level and the ids it needs. Empty = the person's default view. */
export interface GvaView {
  level?: Exclude<GvaLevel, 'no_team'>
  lcId?: string
  functionId?: string
  teamId?: string
  membershipId?: string
}

/** A view (or a breakdown row you can open), with its name. */
export interface GvaTarget {
  level: GvaLevel
  lcId: string | null
  functionId: string | null
  teamId: string | null
  membershipId: string | null
  label: string
}

/** One metric's goal vs actual. `gva` is a ratio (1.3 = 130%); null shows as "–". */
export interface GvaLine {
  metricKey: string
  label: string
  unit: string | null
  aggregation: 'sum' | 'average' | 'latest'
  lowerIsBetter: boolean
  goal: number | null
  actual: number | null
  gva: number | null
  gap: number | null
  /** The catalog heading (Outreach, Exchange, Process times…), for Home's metric picker. */
  category: string | null
  /** EXPA and SONA lines: the view's functions that use the number. Empty for tracked
   * lines, which sit in their function's group. */
  functionKeys: string[]
}

/** One function's productivity table. `score` is the Productivity Score (a ratio). */
export interface GvaGroup {
  functionId: string
  functionKey: string
  label: string
  score: number | null
  lines: GvaLine[]
  /** The metric Home's chart opens on when this function is picked, or null. */
  homeMetricKey: string | null
  /** Which metrics may share a chart with this function's (docs/data-page.md); null: only its own. */
  chartGroup: ChartGroup | null
}

/**
 * A function's chart group. Exchange and Partnerships are separate sales funnels;
 * `joinsAny` (Marketing) may be compared with either.
 */
export interface ChartGroup {
  key: string
  joinsAny: boolean
}

export interface GvaConversion {
  product: string
  fromStage: string
  toStage: string
  rate: number | null
}

export interface GvaReport {
  start: IsoDate
  end: IsoDate
  target: GvaTarget
  /** The breadcrumb, outermost first, ending with `target`. */
  path: GvaTarget[]
  productivity: GvaGroup[]
  performance: GvaLine[]
  conversions: GvaConversion[]
  /** When EXPA numbers were last synced; null if never. */
  lastSyncedAt: string | null
  /** The metric Home's chart opens on: the view's function default, null for LC and
   * Australia views (step 7, docs/home-page.md). */
  homeMetricKey: string | null
}

export interface GvaBreakdownRow {
  /** null for a row that can't be opened ("Not in a team"). */
  target: GvaTarget | null
  label: string
  headcount: number
  goal: number | null
  actual: number | null
  gva: number | null
  gap: number | null
}

export interface GvaBreakdown {
  level: 'lc' | 'function' | 'team' | 'member' | 'none'
  metric: GvaLine
  rows: GvaBreakdownRow[]
}

export interface GvaPoint {
  start: IsoDate
  end: IsoDate
  actual: number | null
  goal: number | null
}

export interface GvaSeries {
  grain: 'week' | 'month'
  points: GvaPoint[]
}

export interface ExchangePeopleCell {
  product: string
  stage: string
  people: number
}

export interface ExchangePeopleOffice {
  lcId: string
  name: string
  isAustralia: boolean
  people: ExchangePeopleCell[]
}

export interface ExchangePeople {
  start: IsoDate
  end: IsoDate
  fetchedAt: string
  offices: ExchangePeopleOffice[]
}
