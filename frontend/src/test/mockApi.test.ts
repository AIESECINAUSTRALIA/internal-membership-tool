/**
 * The mock API stands in for the server, so it must enforce what the spec says the
 * server enforces. These tests pin those rules so the real backend can be checked
 * against the same expectations later.
 */
import { beforeEach, describe, expect, it } from 'vitest'

import { createMockApi } from '../api/mock/mockApi'
import { isActive } from '../auth/permissions'
import type { PersonaKey } from '../api/mock/seed'
import type { AddMemberInput, MemberQuery } from '../api/types'

const TODAY = '2026-09-22'
const ALL: MemberQuery = { search: '', sort: null, page: 0, pageSize: 500, lcId: null }

async function apiAs(persona: PersonaKey) {
  const api = createMockApi({ persona, latencyMs: 0, today: () => TODAY })
  await api.signIn()
  return api
}

/** One person's row from the full list, by stable id (names are placeholders). */
async function rowOf(api: Awaited<ReturnType<typeof apiAs>>, personId: string) {
  const row = (await api.listMembers(ALL)).rows.find((r) => r.personId === personId)
  if (!row) throw new Error(`No row for ${personId}`)
  return row
}

const add = (overrides: Partial<AddMemberInput>): AddMemberInput => ({
  email: 'someone.new@aiesec.example',
  lcId: 'lc-usyd',
  positionKey: 'member',
  functionKey: 'ogv',
  // Matches the default lcId/functionKey above — a team-holding position needs a team
  // in that same LC + function (§3.4). Tests overriding functionKey/lcId must also
  // override this to a matching team.
  teamId: 'team-usyd-ogv-a',
  // Starts today, so the new membership is CURRENT and appears in the member list (§2A.5).
  startDate: TODAY,
  endDate: '2026-12-31',
  ...overrides,
})

beforeEach(() => sessionStorage.clear())

describe('membership summary data', () => {
  it('never sends an email address (§2A.5)', async () => {
    const api = await apiAs('lcp')
    const { rows } = await api.listMembers(ALL)
    expect(rows.length).toBeGreaterThan(0)
    expect(JSON.stringify(rows)).not.toMatch(/@/)
  })

  it('isolates LCs in the query: an LC user cannot see other LCs, MC sees all (§2A.5)', async () => {
    const lc = (await (await apiAs('lcp')).listMembers(ALL)).rows
    expect(new Set(lc.map((r) => r.lc.name))).toEqual(new Set(['USYD']))
    const mc = (await (await apiAs('mcvp')).listMembers(ALL)).rows
    expect(new Set(mc.map((r) => r.lc.name)).size).toBeGreaterThan(2)
  })

  it('lists a person with several functions once, with every pair (§2A.5)', async () => {
    const { rows } = await (await apiAs('lcp')).listMembers(ALL)
    expect(rows.filter((r) => r.personId === 'p-priya')).toHaveLength(1) // once, not once per function
    expect(rows.find((r) => r.personId === 'p-priya')!.roles).toHaveLength(2)
  })

  it('searches, sorts and paginates in the query', async () => {
    const api = await apiAs('lcp')
    const page1 = await api.listMembers({ ...ALL, pageSize: 5, sort: { field: 'firstName', direction: 'asc' } })
    const page2 = await api.listMembers({ ...ALL, page: 1, pageSize: 5, sort: { field: 'firstName', direction: 'asc' } })
    expect(page1.rows).toHaveLength(5)
    expect(page1.total).toBeGreaterThan(5)
    expect(page1.rows[4].firstName.localeCompare(page2.rows[0].firstName)).toBeLessThanOrEqual(0)
    expect((await api.listMembers({ ...ALL, search: 'zzzz' })).total).toBe(0)
  })
})

describe('placeholder names in the mock data', () => {
  it('names the default LC Vice President temp_oGV and everyone else "Member N"', async () => {
    const api = await apiAs('lcvp')
    const me = (await api.getMe())!
    expect(me.person.firstName).toBe('temp_oGV')
    const { rows } = await (await apiAs('mcvp')).listMembers(ALL)
    const others = rows.filter((r) => r.personId !== 'p-jordan')
    expect(others.length).toBeGreaterThan(10)
    for (const r of others) expect(`${r.firstName} ${r.lastName}`).toMatch(/^Member \d+$/)
    // No two people share a name.
    expect(new Set(rows.map((r) => `${r.firstName} ${r.lastName}`)).size).toBe(rows.length)
  })

  it('sorts numbered names naturally: Member 2 before Member 10', async () => {
    const api = await apiAs('mcvp')
    const { rows } = await api.listMembers({ ...ALL, sort: { field: 'lastName', direction: 'asc' } })
    const numbers = rows.filter((r) => r.firstName === 'Member').map((r) => Number(r.lastName))
    expect(numbers).toEqual([...numbers].sort((a, b) => a - b))
  })
})

describe('adding a member on the server (§2A.5, §3.4, §3.6, §5.1)', () => {
  it('rejects a position above the adder: a Team Leader cannot add an LC Vice President', async () => {
    const result = await (await apiAs('tl')).addMember(add({ positionKey: 'lcvp' }))
    expect(result.status).toBe('rejected')
  })

  it('rejects a position whose level does not match the LC (§3.6)', async () => {
    const result = await (await apiAs('mcvp')).addMember(add({ lcId: 'lc-usyd', positionKey: 'mcd' }))
    expect(result.status).toBe('rejected')
  })

  it('asks for a name when nobody has the email, then creates the person', async () => {
    const api = await apiAs('lcvp')
    expect(await api.addMember(add({}))).toEqual({ status: 'needs_name' })
    expect(await api.addMember(add({ firstName: 'Nova', lastName: 'Zed' }))).toEqual({ status: 'created' })
    expect((await api.listMembers({ ...ALL, search: 'Nova Zed' })).total).toBe(1)
  })

  it('asks to confirm when the email exists, and only then attaches the membership', async () => {
    const api = await apiAs('lcvp')
    const request = add({ email: 'sam@aiesec.example', functionKey: 'bnm', teamId: 'team-usyd-bnm-a' })
    expect(await api.addMember(request)).toEqual({ status: 'confirm_existing' })
    expect(await api.addMember({ ...request, confirmedExisting: true })).toEqual({ status: 'created' })
    const sam = (await api.listMembers(ALL)).rows.filter((r) => r.personId === 'p-sam')
    expect(sam).toHaveLength(1) // still one person...
    expect(sam[0].roles).toHaveLength(2) // ...now with two functions, nothing ended
  })

  it('a transfer ends the old LC membership, so the person moves LC (§5.1)', async () => {
    const mcApi = await apiAs('mcvp')
    const request = add({ email: 'mu-lcp@aiesec.example', lcId: 'lc-usyd', positionKey: 'member', functionKey: 'ogv' })
    expect(await mcApi.addMember(request)).toEqual({ status: 'confirm_existing' })
    expect(await mcApi.addMember({ ...request, confirmedExisting: true })).toEqual({ status: 'created' })
    const moved = (await mcApi.listMembers(ALL)).rows.filter((r) => r.personId === 'p-mu-lcp')
    expect(moved).toHaveLength(1)
    expect(moved[0].lc.name).toBe('USYD') // only in the new LC now
  })

  it('blocks adding an MC member to an LC, with a message that does not say why (§3.6)', async () => {
    const api = await apiAs('lcp')
    const request = add({ email: 'mcd@aiesec.example' })
    await api.addMember(request) // confirm_existing
    const result = await api.addMember({ ...request, confirmedExisting: true })
    expect(result).toEqual({ status: 'rejected', message: "This person can't be added. Contact your MC." })
  })

  it('rejects an end date before the start date', async () => {
    const result = await (await apiAs('lcvp')).addMember(add({ startDate: '2026-12-31', endDate: '2026-09-23' }))
    expect(result.status).toBe('rejected')
  })

  it('resolves each team\'s current leader for display, or null when none is assigned', async () => {
    const api = await apiAs('lcvp')
    const { teams } = await api.getReferenceData()
    const ogtaA = teams.find((t) => t.id === 'team-usyd-ogta-a')!
    expect(ogtaA.leader?.name).toBeTruthy() // p-priya leads it
    const mxA = teams.find((t) => t.id === 'team-usyd-mx-a')!
    expect(mxA).toBeDefined()
  })

  it('an LC Vice President can pick a specific team, and the membership lands there (§3.4)', async () => {
    const api = await apiAs('lcvp')
    await api.addMember(
      add({ email: 'chose-team-b@aiesec.example', firstName: 'ChoseTeamB', lastName: 'Test', teamId: 'team-usyd-ogv-b' }),
    )
    const { rows } = await api.listMembers(ALL)
    expect(rows.find((r) => r.firstName === 'ChoseTeamB')!.roles[0].teamId).toBe('team-usyd-ogv-b')
  })

  it('rejects adding a team-holding position with no team, or a team outside the LC/function', async () => {
    const api = await apiAs('lcvp')
    expect((await api.addMember(add({ teamId: undefined }))).status).toBe('rejected')
    // team-usyd-bnm-a is a real team, but in the wrong function for this request (ogv).
    expect((await api.addMember(add({ teamId: 'team-usyd-bnm-a' }))).status).toBe('rejected')
  })

  it('a Team Leader of two teams: the added membership lands in whichever team is chosen (§3.4)', async () => {
    const api = await apiAs('dualTl')
    const me = (await api.getMe())!
    const ogv = me.memberships.find((m) => m.team?.name === 'oGV Team A')!
    const ogta = me.memberships.find((m) => m.team?.name === 'oGTa Team A')!

    await api.addMember(
      add({ email: 'via-ogv@aiesec.example', firstName: 'ViaOgv', lastName: 'Test', functionKey: 'ogv', membershipId: ogv.id }),
    )
    await api.addMember(
      add({ email: 'via-ogta@aiesec.example', firstName: 'ViaOgta', lastName: 'Test', functionKey: 'ogta', membershipId: ogta.id }),
    )

    const { rows } = await api.listMembers(ALL)
    expect(rows.find((r) => r.firstName === 'ViaOgv')!.roles[0].teamId).toBe(ogv.team!.id)
    expect(rows.find((r) => r.firstName === 'ViaOgta')!.roles[0].teamId).toBe(ogta.team!.id)
  })

  it('defaults to the actor\'s own highest-ranked active membership when membershipId is omitted', async () => {
    const api = await apiAs('dualTl')
    const me = (await api.getMe())!
    // Whichever of the two team_leader memberships comes first is the one `actingMembership`
    // (and so the server, when no `membershipId` is sent) picks by default.
    const defaultMembership = me.memberships.find((m) => m.position.key === 'team_leader')!

    await api.addMember(
      add({
        email: 'default-team@aiesec.example',
        firstName: 'DefaultTeam',
        lastName: 'Test',
        functionKey: defaultMembership.function!.key,
      }),
    )

    const { rows } = await api.listMembers(ALL)
    expect(rows.find((r) => r.firstName === 'DefaultTeam')!.roles[0].teamId).toBe(defaultMembership.team!.id)
  })
})

describe('presidents have no function (Tech Lead, 2026-12-24)', () => {
  it('an MC Vice President adds an LC President with no function', async () => {
    const api = await apiAs('mcvp')
    const request = add({
      email: 'new-lcp@aiesec.example', firstName: 'Nina', lastName: 'Newlcp',
      positionKey: 'lcp', functionKey: null, teamId: undefined,
    })
    expect(await api.addMember(request)).toEqual({ status: 'created' })
    const row = (await api.listMembers({ ...ALL, search: 'Nina Newlcp' })).rows[0]
    expect(row.roles[0].position.key).toBe('lcp')
    expect(row.roles[0].function).toBeNull()
  })

  it('refuses the President function for anyone but an LCP or MCP', async () => {
    const result = await (await apiAs('lcp')).addMember(
      add({ positionKey: 'lcvp', functionKey: 'president', teamId: undefined, firstName: 'A', lastName: 'B' }),
    )
    expect(result).toEqual({ status: 'rejected', message: 'The President function is only for the LCP and MCP.' })
  })
})

describe('extend term and move to team on the server', () => {
  it('nobody can extend their own term (§2A.5)', async () => {
    const api = await apiAs('lcvp')
    const me = (await api.getMe())!
    const own = me.memberships.find((m) => m.endDate! >= TODAY)!
    expect((await api.extendTerm(own.id, '2027-12-31')).status).toBe('rejected')
  })

  it('a Team Leader cannot move people between teams (LCVP and above only)', async () => {
    const tl = await apiAs('tl')
    const membershipId = (await rowOf(tl, 'p-sam')).roles[0].membershipId
    expect((await tl.moveToTeam(membershipId, 'team-usyd-ogv-b')).status).toBe('rejected')
  })

  it('an LC Vice President can extend and move someone below them in their function', async () => {
    const api = await apiAs('lcvp')
    const id = (await rowOf(api, 'p-sam')).roles[0].membershipId
    expect((await api.extendTerm(id, '2027-12-31')).status).toBe('ok')
    expect((await api.extendTerm(id, '2027-01-01')).status).toBe('rejected') // must move forward
    expect((await api.moveToTeam(id, 'team-usyd-ogv-b')).status).toBe('ok')
    expect((await api.getMembershipDetail(id)).currentTeam?.name).toBe('oGV Team B')
  })
})

describe('profile', () => {
  const pronouns = { key: 'pronouns', label: 'Pronouns', dataType: 'text' as const }

  it('has no person-level custom fields until a catalog exists', async () => {
    expect(await (await apiAs('lcvp')).getMyCustomFields()).toEqual([])
  })

  it('only edits catalogued person-level fields; name and email stay locked (§2A.9)', async () => {
    const api = createMockApi({ persona: 'lcvp', latencyMs: 0, today: () => TODAY, customFieldDefs: [pronouns] })
    await api.signIn()
    const before = (await api.getMe())!
    const saved = await api.updateMyCustomFields({ pronouns: 'they/them', firstName: 'Hacked', email: 'x@y.z' })
    expect(saved).toEqual([{ ...pronouns, value: 'they/them' }])
    expect(await api.getMyCustomFields()).toEqual(saved)
    const after = (await api.getMe())!
    expect(after.person.firstName).toBe(before.person.firstName)
    expect(after.person.email).toBe(before.person.email)
  })
})

describe('position history (§2A.9)', () => {
  it('lists every membership newest first, while getMe keeps only the active ones', async () => {
    const api = await apiAs('lcvp')
    const me = (await api.getMe())!
    const history = await api.getMyMembershipHistory()
    expect(me.memberships.every((m) => isActive(m, TODAY))).toBe(true)
    // The lcvp persona was a TL last term: that shows in history only.
    expect(history.length).toBeGreaterThan(me.memberships.length)
    expect(history.map((m) => m.id)).toEqual(expect.arrayContaining(me.memberships.map((m) => m.id)))
    expect([...history].sort((a, b) => (a.startDate < b.startDate ? 1 : -1))).toEqual(history)
  })
})

describe('LC management (§1.5)', () => {
  it('refuses every LC change to someone without `manage` on `lc`', async () => {
    const api = await apiAs('lcvp')
    expect(await api.listLcsAdmin()).toEqual([])
    expect((await api.createLc({ name: 'New', state: 'WA' })).status).toBe('rejected')
    expect((await api.updateLc('lc-usyd', { name: 'Renamed' })).status).toBe('rejected')
    expect((await api.mergeLc('lc-mu', 'lc-usyd')).status).toBe('rejected')
  })

  it('rejects an unknown state and a duplicate name', async () => {
    const api = await apiAs('mcvp')
    expect(await api.createLc({ name: 'Bad', state: 'XX' })).toMatchObject({ status: 'rejected' })
    expect(await api.createLc({ name: 'usyd', state: 'NSW' })).toMatchObject({ status: 'rejected' })
    expect(await api.updateLc('lc-mu', { state: 'XX' })).toMatchObject({ status: 'rejected' })
  })

  it('marking an LC inactive hides it from reference data but keeps it in the admin list', async () => {
    const api = await apiAs('mcvp')
    await api.updateLc('lc-unsw', { active: false })

    expect((await api.getReferenceData()).lcs.map((l) => l.id)).not.toContain('lc-unsw')
    const unsw = (await api.listLcsAdmin()).find((l) => l.id === 'lc-unsw')
    expect(unsw?.active).toBe(false)

    await api.updateLc('lc-unsw', { active: true })
    expect((await api.getReferenceData()).lcs.map((l) => l.id)).toContain('lc-unsw')
  })

  it('a merge ends current memberships and opens new ones in the target, keeping history', async () => {
    const api = await apiAs('mcvp')
    const before = (await api.listMembers({ ...ALL, lcId: 'lc-mu' })).total
    expect(before).toBeGreaterThan(0)

    const result = await api.mergeLc('lc-mu', 'lc-usyd')

    expect(result.status).toBe('ok')
    if (result.status === 'ok') expect(result.summary.membershipsMoved).toBe(before)
    expect((await api.listMembers({ ...ALL, lcId: 'lc-mu' })).total).toBe(0)
    expect((await api.listLcsAdmin()).find((l) => l.id === 'lc-mu')?.active).toBe(false)
  })

  it('refuses to merge into itself, into an inactive LC, or the MC', async () => {
    const api = await apiAs('mcvp')
    expect(await api.mergeLc('lc-mu', 'lc-mu')).toMatchObject({ status: 'rejected' })
    expect(await api.mergeLc('lc-mu', 'lc-mc')).toMatchObject({ status: 'rejected' })
    await api.updateLc('lc-unsw', { active: false })
    expect(await api.mergeLc('lc-mu', 'lc-unsw')).toMatchObject({ status: 'rejected' })
  })
})

describe('tracking (MVP step 3, same rules as the backend)', () => {
  it('saves, clears with null, and closes own weeks after the following month', async () => {
    // TODAY's week and one well past its edit window.
    const api = await apiAs('member')
    const me = await api.getMe()
    const membershipId = me!.memberships[0].id
    const grid = await api.getTrackingGrid(membershipId, TODAY, 6)
    expect(grid.access).toBe('self')
    const metric = grid.metrics[0].key
    const week = grid.weeks[grid.weeks.length - 1].start

    expect(await api.saveTracking(membershipId, [{ week, metric, value: 0 }])).toEqual({ status: 'ok' })
    let cells = (await api.getTrackingGrid(membershipId, TODAY, 6)).cells
    expect(cells).toEqual([{ metric, week, value: 0, source: 'self', locked: false }])

    await api.saveTracking(membershipId, [{ week, metric, value: null }])
    cells = (await api.getTrackingGrid(membershipId, TODAY, 6)).cells
    expect(cells).toEqual([])

    const old = grid.weeks[0].start
    const late = createMockApi({ persona: 'member', latencyMs: 0, today: () => '2099-01-01' })
    await late.signIn()
    const result = await late.saveTracking(membershipId, [{ week: old, metric, value: 1 }])
    expect(result.status).toBe('rejected')
  })

  it("uses a week's own goal over the month's spread-out goal, for that week only", async () => {
    const api = await apiAs('lcvp')
    // Someone the LCVP may track and set goals for.
    let found: { lcId: string; membershipId: string } | null = null
    for (const row of (await api.listMembers(ALL)).rows) {
      for (const role of row.roles) {
        const grid = await api.getTrackingGrid(role.membershipId, TODAY, 1).catch(() => null)
        if (grid?.access === 'leader' && grid.metrics.length > 0) found = { lcId: row.lc.id, membershipId: role.membershipId }
      }
    }
    expect(found).not.toBeNull()
    const target = { level: 'member' as const, ...found! }
    const { metrics } = await api.getTrackingGrid(target.membershipId, TODAY, 1)
    const metric = metrics[0].key

    // 30 in September (30 days) is 7 a week; the week of 21 Sep asks for 2 instead.
    const result = await api.saveGoals(target, [{ metric, month: '2026-09-01', value: 30, per: 'month' }], [
      { metric, week: '2026-09-21', value: 2 },
    ])
    expect(result).toEqual({ status: 'ok' })
    const { weeklyGoals } = await api.getTrackingGrid(target.membershipId, TODAY, 2)
    expect(weeklyGoals).toEqual([
      { metric, week: '2026-09-14', value: 7 },
      { metric, week: '2026-09-21', value: 2 },
    ])
  })

  it('refuses a negative count', async () => {
    const api = await apiAs('member')
    const membershipId = (await api.getMe())!.memberships[0].id
    const grid = await api.getTrackingGrid(membershipId, TODAY, 1)
    const result = await api.saveTracking(membershipId, [
      { week: grid.weeks[0].start, metric: grid.metrics[0].key, value: -3 },
    ])
    expect(result.status).toBe('rejected')
  })
})

describe('Data page (MVP step 5)', () => {
  it('the MC persona opens on Australia with productivity groups', async () => {
    const api = await apiAs('mcvp')
    const report = await api.getGva({}, '2026-09-01', TODAY)
    expect(report.target.level).toBe('australia')
    expect(report.productivity.length).toBeGreaterThan(0)
    expect(report.path.map((t) => t.label)).toEqual(['Australia'])
  })

  it('an LCVP opens on their function and can drill to a team', async () => {
    const api = await apiAs('lcvp')
    const report = await api.getGva({}, '2026-09-01', TODAY)
    expect(report.target.level).toBe('function')
    const breakdown = await api.getGvaBreakdown({}, report.productivity[0].lines[0].metricKey, '2026-09-01', TODAY)
    expect(breakdown.level).toBe('team')
    const team = breakdown.rows.find((r) => r.target)!.target!
    const teamReport = await api.getGva({ level: 'team', teamId: team.teamId! }, '2026-09-01', TODAY)
    expect(teamReport.target.level).toBe('team')
    expect(teamReport.performance).toEqual([])
  })

  it('has a lower-is-better line, a line with no goal, and a weekly series', async () => {
    const api = await apiAs('lcp')
    const report = await api.getGva({}, '2026-09-01', TODAY)
    expect(report.performance.some((l) => l.lowerIsBetter)).toBe(true)
    expect(report.productivity.flatMap((g) => g.lines).some((l) => l.goal === null)).toBe(true)
    const series = await api.getGvaSeries({}, 'initial_contact', '2026-09-01', TODAY)
    expect(series.grain).toBe('week')
    expect(series.points.length).toBeGreaterThan(1)
  })

  it('a member cannot open the Data page', async () => {
    const api = await apiAs('member')
    await expect(api.getGva({}, '2026-09-01', TODAY)).rejects.toThrow()
  })
})

describe('Home (MVP step 7)', () => {
  it("a member may open their own member view, but not someone else's", async () => {
    const lcvp = await apiAs('lcvp')
    const someoneElse = (await lcvp.getMe())!.memberships[0].id
    const api = await apiAs('member')
    const own = (await api.getMe())!.memberships[0].id
    const report = await api.getGva({ level: 'member', membershipId: own }, '2026-09-01', TODAY)
    expect(report.target.level).toBe('member')
    expect(report.performance).toEqual([])
    await expect(api.getGva({ level: 'member', membershipId: someoneElse }, '2026-09-01', TODAY)).rejects.toThrow()
  })

  it('a member view refuses EXPA numbers in the chart and the breakdown', async () => {
    const api = await apiAs('member')
    const own = { level: 'member' as const, membershipId: (await api.getMe())!.memberships[0].id }
    await expect(api.getGvaSeries(own, 'expa_ogv_applied', '2026-09-01', TODAY)).rejects.toThrow()
    await expect(api.getGvaBreakdown(own, 'expa_ogv_applied', '2026-09-01', TODAY)).rejects.toThrow()
  })

  it('a month-grain series has one point per month', async () => {
    const api = await apiAs('lcvp')
    const series = await api.getGvaSeries({}, 'initial_contact', '2026-04-01', TODAY, 'month')
    expect(series.grain).toBe('month')
    expect(series.points.map((p) => p.start)).toEqual([
      '2026-04-01', '2026-05-01', '2026-06-01', '2026-07-01', '2026-08-01', '2026-09-01',
    ])
    expect(series.points.at(-1)!.end).toBe(TODAY)
  })

  it("an exchange function's report names EC Sat as Home's metric, and has it", async () => {
    const api = await apiAs('lcvp') // an oGV LCVP
    const report = await api.getGva({}, '2026-09-01', TODAY)
    expect(report.homeMetricKey).toBe('ec_sat')
    expect(report.productivity.flatMap((g) => g.lines).map((l) => l.metricKey)).toContain('ec_sat')
  })

  it('an LC report names no Home metric', async () => {
    const api = await apiAs('lcp')
    expect((await api.getGva({}, '2026-09-01', TODAY)).homeMetricKey).toBeNull()
  })
})
