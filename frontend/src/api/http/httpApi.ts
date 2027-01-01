/**
 * Real HTTP implementation of the `Api` interface (Spec §2A.5 — ticket DEV-0043).
 *
 * Wired to the real backend so far:
 *   getReferenceData, listMembers, addMember, getMembershipDetail, extendTerm,
 *   moveToTeam, correctMemberDetails (§2A.5)
 *   getMyCustomFields, updateMyCustomFields, getMyMembershipHistory (Profile, §2A.9 — DEV-0045)
 *
 * Every other method comes from `options.fallback` (today, the mock), so the rest
 * of the app keeps running while those backend tickets are still in progress.
 *
 * AUTH: this file doesn't know how people sign in. The browser sends the
 * backend's HttpOnly session cookie with every request (`credentials: 'same-origin'`).
 * The backend decides who the caller is from that session, never from anything
 * else we send. A 401 notifies the authentication provider that the session
 * may have expired or been revoked.
 *
 * URL SHAPE (backend route → frontend method):
 *   GET  /api/v1/reference/membership-options → getReferenceData
 *   POST /api/v1/members/summary           → listMembers
 *   POST /api/v1/members                   → addMember
 *   GET  /api/v1/members/:id               → getMembershipDetail
 *   POST /api/v1/members/:id/extend-term   → extendTerm
 *   POST /api/v1/members/:id/move-to-team  → moveToTeam
 *   POST /api/v1/members/:id/correct       → correctMemberDetails
 *   GET  /api/v1/me/custom-fields          → getMyCustomFields
 *   PATCH /api/v1/me/custom-fields         → updateMyCustomFields
 *   GET  /api/v1/me/memberships            → getMyMembershipHistory
 *   GET/POST /api/v1/people, PATCH /people/:id, POST /people/:id/(de|re)activate
 *                                          → listPeopleAdmin, createPerson, updatePerson, …
 *   GET/POST /api/v1/people/:id/memberships → listPersonMemberships, assignMembership
 *   PATCH /api/v1/memberships/:id, POST …/end → correctMembership, endMembership
 *   GET/PUT /api/v1/tracking/:membershipId  → getTrackingGrid, saveTracking
 *   GET /api/v1/tracking/mine → listMyTrackingMemberships
 *   GET /api/v1/tracking/teams, GET/PUT …/teams/:id → listTrackableTeams, getTeamWeek, saveTeamWeek
 *   GET /api/v1/goals/targets, GET/PUT /api/v1/goals → getGoalTargets, getGoals, saveGoals
 *   GET /api/v1/analytics/gva, …/breakdown, …/series → getGva, getGvaBreakdown, getGvaSeries
 *   GET /api/v1/exchange/people            → getExchangePeople
 */

import type {
  ActionResult,
  ReferenceData,
  AddMemberInput,
  AddMemberResult,
  Api,
  CustomField,
  CustomFieldValue,
  MembershipView,
  IsoDate,
  MemberQuery,
  MembershipDetail,
  Page,
  MemberSummaryRow,
  AdminPersonRow,
  AdminPersonInput,
  AdminPersonQuery,
  AdminMembershipRow,
  AssignMembershipInput,
  CorrectDetailsInput,
  CorrectMembershipInput,
  GoalChange,
  WeekGoalChange,
  GoalSheet,
  GoalTarget,
  GoalTargets,
  MyTrackingMembership,
  TeamSaveResult,
  TeamWeek,
  TeamWeekChange,
  TrackableTeam,
  TrackingCellChange,
  TrackingGrid,
  ExchangePeople,
  GvaBreakdown,
  GvaReport,
  GvaSeries,
  GvaTarget,
  GvaView,
} from '../types'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/**
 * A database id from the frontend's string id: '12' → 12. Anything else → null.
 * A non-numeric id (e.g. the mock's 'lc-usyd') means the form was built from stale
 * reference data, so the caller refuses it rather than sending it to the backend.
 */
function toDbId(id: string | undefined | null): number | null {
  return id != null && /^\d+$/.test(id) ? Number(id) : null
}

/** What the user sees when a form holds an id the backend can't accept. */
const STALE_FORM: { status: 'rejected'; message: string } = {
  status: 'rejected',
  message: 'The form is out of date. Close it and try again.',
}

// ---------------------------------------------------------------------------
// Options
// ---------------------------------------------------------------------------

export interface HttpApiOptions {
  /** The API origin. '' = same origin (Firebase Hosting forwards /api/**). */
  baseUrl?: string
  /** The `Api` that still answers methods without backend endpoints (today, the mock). */
  fallback: Api
  /** Called when the backend rejects an expired, revoked or missing session. */
  onUnauthorized?: () => void
}

// ---------------------------------------------------------------------------
// HTTP helpers
// ---------------------------------------------------------------------------

/** A non-2xx answer from the backend. `status` lets callers word the error. */
export class HttpError extends Error {
  readonly status: number
  /** The server's own explanation (FastAPI's `{"detail": "..."}`), when it gave one. */
  readonly detail: string | null

  constructor(method: string, path: string, status: number, text: string) {
    super(`${method} ${path} → ${status}: ${text}`)
    this.name = 'HttpError'
    this.status = status
    this.detail = detailFrom(text)
  }
}

function detailFrom(text: string): string | null {
  try {
    const detail: unknown = JSON.parse(text)?.detail
    return typeof detail === 'string' ? detail : null
  } catch {
    return null
  }
}

interface Transport {
  post<T>(path: string, body: unknown): Promise<T>
  patch<T>(path: string, body: unknown): Promise<T>
  put<T>(path: string, body: unknown): Promise<T>
  get<T>(path: string): Promise<T>
}

function createTransport(options: HttpApiOptions): Transport {
  const baseUrl = (options.baseUrl ?? '').replace(/\/+$/, '')

  async function request<T>(
    method: 'GET' | 'POST' | 'PATCH' | 'PUT',
    path: string,
    body?: unknown,
  ): Promise<T> {
    const res = await fetch(`${baseUrl}${path}`, {
      method,
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })

    if (!res.ok) {
      if (res.status === 401) {
        options.onUnauthorized?.()
      }

      const text = await res.text().catch(() => res.statusText)
      throw new HttpError(method, path, res.status, text)
    }

    return res.json() as Promise<T>
  }

  return {
    post: (path, body) => request('POST', path, body),
    patch: (path, body) => request('PATCH', path, body),
    put: (path, body) => request('PUT', path, body),
    get: (path) => request('GET', path),
  }
}

/** What the user sees when a change could not be saved, by HTTP status. */
function failureMessage(error: unknown, notFound?: string): string {
  const status = error instanceof HttpError ? error.status : null
  if (status === 401) return 'Your session has expired. Sign in again.'
  // A 403 may carry its own reason (e.g. "You can't do this to your own record."), so
  // show that when there is one; otherwise the generic text.
  if (status === 403) {
    return error instanceof HttpError && error.detail ? error.detail : "You don't have permission to do that."
  }
  if (status === 404) return notFound ?? 'That membership no longer exists. Refresh the page.'
  // 400 and 409 carry a sentence written for the admin (e.g. "Someone already has
  // that email address."), so show it as it is.
  if ((status === 400 || status === 409) && error instanceof HttpError && error.detail) {
    return error.detail
  }
  return 'Something went wrong. Try again.'
}

/**
 * Runs a write request. Writes never throw: the dialogs only look at `status`, so a
 * failure (HTTP error or no network) comes back as a rejection the user can read.
 * Reads (listMembers, getMembershipDetail, getReferenceData) still throw, and the
 * pages show their own error state.
 */
async function action<T>(
  send: () => Promise<T>,
  notFound?: string,
): Promise<T | { status: 'rejected'; message: string }> {
  try {
    return await send()
  } catch (error) {
    return { status: 'rejected', message: failureMessage(error, notFound) }
  }
}

/** A membership id, made safe to put in a URL path. */
function idPath(membershipId: string): string {
  return `/api/v1/members/${encodeURIComponent(membershipId)}`
}

/** The 404 text for the people methods (the default text is about memberships). */
const PERSON_NOT_FOUND = 'That person no longer exists. Refresh the page.'

/** Turns a write's answer into an `ActionResult`. A person row (the people endpoints
 * answer with the saved person) or `{status: 'ok'}` is a success. */
function toActionResult(result: { status?: string; message?: string }): ActionResult {
  if (result.status === 'rejected') {
    return { status: 'rejected', message: result.message ?? 'Unknown error' }
  }
  // A failed `action()` is already `rejected`, handled above. Anything else saved.
  return { status: 'ok' }
}

/** The Data page's query: the range, then only the view's ids that are set. */
function gvaParams(view: GvaView, start: IsoDate, end: IsoDate, metricKey?: string): string {
  const params = new URLSearchParams({ start, end })
  for (const key of ['level', 'lcId', 'functionId', 'teamId', 'membershipId'] as const) {
    const value = view[key]
    if (value) params.set(key, value)
  }
  if (metricKey) params.set('metric', metricKey)
  return params.toString()
}

/** A Data page target as the backend sends it: numeric ids. */
interface WireTarget {
  level: GvaTarget['level']
  lcId: number | null
  functionId: number | null
  teamId: number | null
  membershipId: number | null
  label: string
}

/** A Data page target with the backend's numeric ids turned into the frontend's strings. */
function gvaTarget(target: WireTarget): GvaTarget {
  const id = (value: number | null) => (value === null ? null : String(value))
  return {
    level: target.level,
    lcId: id(target.lcId),
    functionId: id(target.functionId),
    teamId: id(target.teamId),
    membershipId: id(target.membershipId),
    label: target.label,
  }
}

/** A goal target as query parameters: the level, its LC and the one id it needs. */
function goalTargetParams(target: GoalTarget): Record<string, string> {
  const params: Record<string, string> = { level: target.level, lcId: target.lcId }
  if (target.level === 'function') params.functionId = target.functionId
  if (target.level === 'team') params.teamId = target.teamId
  if (target.level === 'member') params.membershipId = target.membershipId
  return params
}

/** A goal target as the backend's JSON body (numeric ids), or null if an id is stale. */
function goalTargetBody(target: GoalTarget): Record<string, string | number> | null {
  const numeric = Object.entries(goalTargetParams(target)).map(([key, value]) =>
    key === 'level' ? ([key, value] as const) : ([key, toDbId(value)] as const),
  )
  if (numeric.some(([, value]) => value === null)) return null
  return Object.fromEntries(numeric) as Record<string, string | number>
}

// ---------------------------------------------------------------------------
// Factory
// ---------------------------------------------------------------------------

/**
 * Creates an `Api` implementation that:
 * - Calls the real FastAPI backend for the Membership page, Profile and Admin people methods.
 * - Uses `options.fallback` for everything else (getMe, signIn, signOut, admin, …).
 */
export function createHttpApi(options: HttpApiOptions): Api {
  const http = createTransport(options)

  return {
    ...options.fallback,

    /**
     * Every list the Membership page and Add member pick from (LCs, terms, teams,
     * positions, functions) comes from the backend, so ids and keys are the
     * database's (step 2.1). There is deliberately no fallback to the mock: a failed
     * call throws, and pages show their not-loaded state instead of mock ids.
     */
    async getReferenceData(): Promise<ReferenceData> {
      return http.get<ReferenceData>('/api/v1/reference/membership-options')
    },

    // -------------------------------------------------------------------
    // Membership summary — REAL backend (Spec §2A.5)
    // -------------------------------------------------------------------

    async listMembers(query: MemberQuery): Promise<Page<MemberSummaryRow>> {
      return http.post<Page<MemberSummaryRow>>('/api/v1/members/summary', query)
    },

    async addMember(input: AddMemberInput): Promise<AddMemberResult> {
      const lcId = toDbId(input.lcId)
      const teamId = toDbId(input.teamId)
      const termId = toDbId(input.termId)
      // Which of the actor's own memberships this add is made under (optional).
      const actingMembershipId = toDbId(input.membershipId)
      // An id that was given but isn't numeric came from stale reference data.
      const stale =
        lcId === null ||
        (input.teamId && teamId === null) ||
        (input.termId && termId === null) ||
        (input.membershipId && actingMembershipId === null)
      if (stale) return STALE_FORM
      const body = {
        email: input.email,
        lcId,
        positionKey: input.positionKey,
        functionKey: input.functionKey,
        teamId,
        startDate: input.startDate,
        endDate: input.endDate,
        termId,
        firstName: input.firstName ?? null,
        lastName: input.lastName ?? null,
        confirmedExisting: input.confirmedExisting ?? false,
        membershipId: actingMembershipId,
      }
      const result = await action(() => http.post<{ status: string; message?: string }>('/api/v1/members', body))
      // Narrow to the union type the frontend `Api` expects
      if (result.status === 'needs_name') return { status: 'needs_name' }
      if (result.status === 'confirm_existing') return { status: 'confirm_existing' }
      if (result.status === 'created') return { status: 'created' }
      return { status: 'rejected', message: result.message ?? 'Unknown error' }
    },

    async getMembershipDetail(membershipId: string): Promise<MembershipDetail> {
      return http.get<MembershipDetail>(idPath(membershipId))
    },

    async extendTerm(membershipId: string, newEndDate: IsoDate): Promise<ActionResult> {
      const result = await action(() =>
        http.post<{ status: string; message?: string }>(`${idPath(membershipId)}/extend-term`, { newEndDate }),
      )
      if (result.status === 'ok') return { status: 'ok' }
      return { status: 'rejected', message: result.message ?? 'Unknown error' }
    },

    async correctMemberDetails(membershipId: string, changes: CorrectDetailsInput): Promise<ActionResult> {
      const result = await action(() =>
        http.post<{ status: string; message?: string }>(`${idPath(membershipId)}/correct`, changes),
      )
      return toActionResult(result)
    },

    async moveToTeam(membershipId: string, teamId: string): Promise<ActionResult> {
      const dbTeamId = toDbId(teamId)
      if (dbTeamId === null) return STALE_FORM
      const result = await action(() =>
        http.post<{ status: string; message?: string }>(`${idPath(membershipId)}/move-to-team`, { teamId: dbTeamId }),
      )
      if (result.status === 'ok') return { status: 'ok' }
      return { status: 'rejected', message: result.message ?? 'Unknown error' }
    },

    // -------------------------------------------------------------------
    // Admin console: People and Memberships — REAL backend (DEV-47)
    // -------------------------------------------------------------------

    async listPeopleAdmin(query: AdminPersonQuery): Promise<Page<AdminPersonRow>> {
      const params = new URLSearchParams({
        search: query.search,
        page: String(query.page),
        pageSize: String(query.pageSize),
      })
      return http.get<Page<AdminPersonRow>>(`/api/v1/people?${params.toString()}`)
    },

    async createPerson(input: AdminPersonInput): Promise<ActionResult> {
      const result = await action(() => http.post<AdminPersonRow>('/api/v1/people', input), PERSON_NOT_FOUND)
      return toActionResult(result)
    },

    async updatePerson(personId: string, changes: Partial<AdminPersonInput>): Promise<ActionResult> {
      const id = toDbId(personId)
      if (id === null) return STALE_FORM
      const result = await action(() => http.patch<AdminPersonRow>(`/api/v1/people/${id}`, changes), PERSON_NOT_FOUND)
      return toActionResult(result)
    },

    async deactivatePerson(personId: string): Promise<ActionResult> {
      const id = toDbId(personId)
      if (id === null) return STALE_FORM
      const result = await action(() => http.post<AdminPersonRow>(`/api/v1/people/${id}/deactivate`, {}), PERSON_NOT_FOUND)
      return toActionResult(result)
    },

    async unlinkExpa(personId: string): Promise<ActionResult> {
      const id = toDbId(personId)
      if (id === null) return STALE_FORM
      const result = await action(() => http.post<AdminPersonRow>(`/api/v1/people/${id}/unlink-expa`, {}), PERSON_NOT_FOUND)
      return toActionResult(result)
    },

    async reactivatePerson(personId: string): Promise<ActionResult> {
      const id = toDbId(personId)
      if (id === null) return STALE_FORM
      const result = await action(() => http.post<AdminPersonRow>(`/api/v1/people/${id}/reactivate`, {}), PERSON_NOT_FOUND)
      return toActionResult(result)
    },

    async listPersonMemberships(personId: string): Promise<AdminMembershipRow[]> {
      return http.get<AdminMembershipRow[]>(`/api/v1/people/${encodeURIComponent(personId)}/memberships`)
    },

    async assignMembership(personId: string, input: AssignMembershipInput): Promise<ActionResult> {
      const id = toDbId(personId)
      const lcId = toDbId(input.lcId)
      if (id === null || lcId === null) return STALE_FORM
      const body = { ...input, lcId }
      const result = await action(
        () => http.post<{ status: string; message?: string }>(`/api/v1/people/${id}/memberships`, body),
        PERSON_NOT_FOUND,
      )
      return toActionResult(result)
    },

    async correctMembership(membershipId: string, changes: CorrectMembershipInput): Promise<ActionResult> {
      const id = toDbId(membershipId)
      if (id === null) return STALE_FORM
      const result = await action(() =>
        http.patch<{ status: string; message?: string }>(`/api/v1/memberships/${id}`, changes),
      )
      return toActionResult(result)
    },

    async endMembership(membershipId: string, endDate: IsoDate): Promise<ActionResult> {
      const id = toDbId(membershipId)
      if (id === null) return STALE_FORM
      const result = await action(() =>
        http.post<{ status: string; message?: string }>(`/api/v1/memberships/${id}/end`, { endDate }),
      )
      return toActionResult(result)
    },

    // -------------------------------------------------------------------
    // Profile — REAL backend (Spec §2A.9)
    // -------------------------------------------------------------------

    // -------------------------------------------------------------------
    // Tracking and goals — REAL backend (§2A.6, MVP step 3)
    // The backend sends numeric ids; the frontend keeps ids as strings.
    // -------------------------------------------------------------------

    async getTrackingGrid(membershipId: string, end?: IsoDate, weeks?: number): Promise<TrackingGrid> {
      const params = new URLSearchParams()
      if (end) params.set('end', end)
      if (weeks) params.set('weeks', String(weeks))
      const query = params.toString() ? `?${params}` : ''
      const grid = await http.get<Omit<TrackingGrid, 'membershipId'> & { membershipId: number }>(
        `/api/v1/tracking/${encodeURIComponent(membershipId)}${query}`,
      )
      return { ...grid, membershipId: String(grid.membershipId) }
    },

    async saveTracking(membershipId: string, changes: TrackingCellChange[]): Promise<ActionResult> {
      const result = await action(() =>
        http.put<{ status: string; message?: string }>(`/api/v1/tracking/${encodeURIComponent(membershipId)}`, {
          changes,
        }),
      )
      return toActionResult(result)
    },

    async listMyTrackingMemberships(): Promise<MyTrackingMembership[]> {
      const rows = await http.get<(Omit<MyTrackingMembership, 'id'> & { membershipId: number })[]>(
        '/api/v1/tracking/mine',
      )
      return rows.map(({ membershipId, ...rest }) => ({ ...rest, id: String(membershipId) }))
    },

    async listTrackableTeams(lcId?: string): Promise<TrackableTeam[]> {
      const query = lcId ? `?lcId=${encodeURIComponent(lcId)}` : ''
      const teams = await http.get<(Omit<TrackableTeam, 'teamId'> & { teamId: number })[]>(
        `/api/v1/tracking/teams${query}`,
      )
      return teams.map((team) => ({ ...team, teamId: String(team.teamId) }))
    },

    async getTeamWeek(teamId: string, week: IsoDate): Promise<TeamWeek> {
      type Row = Omit<TeamWeek['rows'][number], 'membershipId'> & { membershipId: number }
      const body = await http.get<Omit<TeamWeek, 'teamId' | 'rows'> & { teamId: number; rows: Row[] }>(
        `/api/v1/tracking/teams/${encodeURIComponent(teamId)}?week=${encodeURIComponent(week)}`,
      )
      return {
        ...body,
        teamId: String(body.teamId),
        rows: body.rows.map((row) => ({ ...row, membershipId: String(row.membershipId) })),
      }
    },

    async saveTeamWeek(teamId: string, week: IsoDate, rows: TeamWeekChange[]): Promise<TeamSaveResult> {
      const ids = rows.map((row) => toDbId(row.membershipId))
      if (ids.some((id) => id === null)) return { ...STALE_FORM, membershipId: null }
      const result = await action(() =>
        http.put<{ status: string; message?: string; membershipId?: number | null }>(
          `/api/v1/tracking/teams/${encodeURIComponent(teamId)}`,
          { week, rows: rows.map((row, i) => ({ membershipId: ids[i], values: row.values })) },
        ),
      )
      if (result.status === 'rejected') {
        const refused = 'membershipId' in result && result.membershipId != null ? String(result.membershipId) : null
        return { status: 'rejected', message: result.message ?? 'Unknown error', membershipId: refused }
      }
      return { status: 'ok' }
    },

    async getGoalTargets(lcId?: string): Promise<GoalTargets> {
      const query = lcId ? `?lcId=${encodeURIComponent(lcId)}` : ''
      const body = await http.get<{
        functions: { lcId: number; functionId: number; label: string }[]
        teams: { lcId: number; teamId: number; label: string }[]
      }>(`/api/v1/goals/targets${query}`)
      return {
        functions: body.functions.map((f) => ({ lcId: String(f.lcId), functionId: String(f.functionId), label: f.label })),
        teams: body.teams.map((t) => ({ lcId: String(t.lcId), teamId: String(t.teamId), label: t.label })),
      }
    },

    async getGoals(target: GoalTarget, start?: IsoDate, end?: IsoDate): Promise<GoalSheet> {
      const params = new URLSearchParams(goalTargetParams(target))
      if (start) params.set('start', start)
      if (end) params.set('end', end)
      return http.get<GoalSheet>(`/api/v1/goals?${params}`)
    },

    async saveGoals(target: GoalTarget, changes: GoalChange[], weekChanges: WeekGoalChange[] = []): Promise<ActionResult> {
      const body = goalTargetBody(target)
      if (body === null) return STALE_FORM
      const result = await action(() =>
        http.put<{ status: string; message?: string }>('/api/v1/goals', { target: body, changes, weekChanges }),
      )
      return toActionResult(result)
    },

    async getGva(view: GvaView, start: IsoDate, end: IsoDate): Promise<GvaReport> {
      type Body = Omit<GvaReport, 'target' | 'path' | 'productivity'> & {
        target: WireTarget
        path: WireTarget[]
        productivity: (Omit<GvaReport['productivity'][number], 'functionId'> & { functionId: number })[]
      }
      const body = await http.get<Body>(`/api/v1/analytics/gva?${gvaParams(view, start, end)}`)
      return {
        ...body,
        target: gvaTarget(body.target),
        path: body.path.map(gvaTarget),
        productivity: body.productivity.map((group) => ({ ...group, functionId: String(group.functionId) })),
      }
    },

    async getGvaBreakdown(view: GvaView, metricKey: string, start: IsoDate, end: IsoDate): Promise<GvaBreakdown> {
      type Body = Omit<GvaBreakdown, 'rows'> & {
        rows: (Omit<GvaBreakdown['rows'][number], 'target'> & { target: WireTarget | null })[]
      }
      const body = await http.get<Body>(`/api/v1/analytics/breakdown?${gvaParams(view, start, end, metricKey)}`)
      return { ...body, rows: body.rows.map((row) => ({ ...row, target: row.target ? gvaTarget(row.target) : null })) }
    },

    async getGvaSeries(view: GvaView, metricKey: string, start: IsoDate, end: IsoDate, grain?: 'month'): Promise<GvaSeries> {
      const query = gvaParams(view, start, end, metricKey) + (grain ? `&grain=${grain}` : '')
      return http.get<GvaSeries>(`/api/v1/analytics/series?${query}`)
    },

    async getExchangePeople(start: IsoDate, end: IsoDate): Promise<ExchangePeople> {
      type Body = Omit<ExchangePeople, 'offices'> & {
        offices: (Omit<ExchangePeople['offices'][number], 'lcId'> & { lcId: number })[]
      }
      const body = await http.get<Body>(`/api/v1/exchange/people?${new URLSearchParams({ start, end })}`)
      return { ...body, offices: body.offices.map((office) => ({ ...office, lcId: String(office.lcId) })) }
    },

    async getMyCustomFields(): Promise<CustomField[]> {
      return http.get<CustomField[]>('/api/v1/me/custom-fields')
    },

    async getMyMembershipHistory(): Promise<MembershipView[]> {
      return http.get<MembershipView[]>('/api/v1/me/memberships')
    },

    /** Throws `HttpError` when the save is refused; a 422's `detail` says which field. */
    async updateMyCustomFields(values: Record<string, CustomFieldValue>): Promise<CustomField[]> {
      return http.patch<CustomField[]>('/api/v1/me/custom-fields', values)
    },
  }
}
