/**
 * "Edit details" on the Members page (spec §2A.5; Tech Lead, 2026-12-22).
 *
 * LCVP and above can fix a mistake in a member's or TL's position, function or dates,
 * in any function of their LC. The rules are the Admin console's Correct rules; the
 * mock API applies the same ones as the backend.
 *
 * The dialog and the "..." menu are rendered directly: on the page, the menu lives
 * inside the Data Grid, which jsdom cannot lay out.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { PersonaKey } from '../api/mock/seed'
import type { Api, Me, MemberSummaryRow } from '../api/types'
import { actorFromMe, rowActions } from '../auth/permissions'
import { ManageMembershipDialog } from '../features/membership/ManageMembershipDialog'
import { ManageMembershipPanel } from '../features/membership/ManageMembershipPanel'
import { MemberActionsMenu } from '../features/membership/MemberActionsMenu'

const TODAY = '2026-09-22'

async function signInAs(persona: PersonaKey) {
  const api = createMockApi({ persona, latencyMs: 0, today: () => TODAY })
  await api.signIn()
  const me = (await api.getMe()) as Me
  const { rows } = await api.listMembers({ search: '', sort: null, page: 0, pageSize: 500, lcId: null })
  return { api, me, actor: actorFromMe(me, TODAY), rows }
}

/** A USYD BnM Member: in a team, and in another function from the default LCVP (oGV). */
function bnmMember(rows: MemberSummaryRow[]) {
  const row = rows.find(
    (r) => r.lc.name === 'USYD' && r.roles.length === 1 && r.roles[0].function?.key === 'bnm' && r.roles[0].position.key === 'member',
  )
  if (!row) throw new Error('No USYD BnM member in the seed')
  return row
}

function renderWithApi(api: Api, ui: React.ReactNode) {
  render(
    <MemoryRouter>
      <AppProviders api={api}>{ui}</AppProviders>
    </MemoryRouter>,
  )
}

/** Types a whole date into an MUI date field, the way a paste would. */
function setDate(label: string, ddmmyyyy: string) {
  const group = screen.getByRole('group', { name: label })
  const input = group.parentElement!.querySelector('input')!
  fireEvent.change(input, { target: { value: ddmmyyyy } })
}

/** Opens a select once the membership has loaded, then picks an option. */
async function chooseOption(label: string, option: RegExp) {
  fireEvent.mouseDown(await within(screen.getByRole('dialog')).findByRole('combobox', { name: label }))
  fireEvent.click(await screen.findByRole('option', { name: option }))
}

beforeEach(() => sessionStorage.clear())

describe('Edit details', () => {
  it("edits a member's position and end date", async () => {
    const { api, rows } = await signInAs('lcvp')
    const row = bnmMember(rows)
    const membershipId = row.roles[0].membershipId
    let done = ''
    renderWithApi(
      api,
      <ManageMembershipDialog kind="details" row={row} eligibleRoleIds={[membershipId]} onClose={() => {}} onDone={(m) => (done = m)} />,
    )

    expect(await screen.findByText(/Use this to fix a mistake/)).toBeInTheDocument()
    await chooseOption('Position', /^Team Leader/)
    setDate('End date', '31/01/2027')
    fireEvent.click(screen.getByRole('button', { name: 'Edit details' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Save details' }))

    await waitFor(() => expect(done).toBe('Details saved'))
    const detail = await api.getMembershipDetail(membershipId)
    expect(detail.position.key).toBe('team_leader')
    expect(detail.endDate).toBe('2027-01-31')
  })

  it("shows the server's refusal for a function change after team history", async () => {
    const { api, rows } = await signInAs('lcvp')
    const row = bnmMember(rows)
    const membershipId = row.roles[0].membershipId
    renderWithApi(
      api,
      <ManageMembershipDialog kind="details" row={row} eligibleRoleIds={[membershipId]} onClose={() => {}} onDone={() => {}} />,
    )

    await screen.findByText(/Use this to fix a mistake/)
    await chooseOption('Function', /\(oGV\)/)
    fireEvent.click(screen.getByRole('button', { name: 'Edit details' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Save details' }))

    expect(await screen.findByText(/add them to the other function with Add member/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save details' })).toBeInTheDocument() // still open
    expect((await api.getMembershipDetail(membershipId)).function?.key).toBe('bnm')
  })

  it('hides Edit details from a Team Leader', async () => {
    const { me, actor, rows } = await signInAs('tl')
    const sam = rows.find((r) => r.personId === 'p-sam')!
    renderWithApi(
      createMockApi({ latencyMs: 0 }),
      <MemberActionsMenu row={sam} actions={rowActions(actor, me.permissions, sam)} onChoose={() => {}} />,
    )

    fireEvent.click(screen.getByRole('button', { name: /^Actions for/ }))
    expect(screen.getByRole('menuitem', { name: 'Extend term' })).toBeInTheDocument()
    expect(screen.queryByRole('menuitem', { name: 'Edit details' })).not.toBeInTheDocument()
  })

  it('shows Edit details to an LCVP', async () => {
    const { me, actor, rows } = await signInAs('lcvp')
    const row = bnmMember(rows)
    renderWithApi(
      createMockApi({ latencyMs: 0 }),
      <MemberActionsMenu row={row} actions={rowActions(actor, me.permissions, row)} onChoose={() => {}} />,
    )

    fireEvent.click(screen.getByRole('button', { name: /^Actions for/ }))
    expect(screen.getByRole('menuitem', { name: 'Edit details' })).toBeInTheDocument()
  })

  it('offers only positions below the actor', async () => {
    const { api, rows } = await signInAs('lcvp')
    const row = bnmMember(rows)
    const membershipId = row.roles[0].membershipId
    renderWithApi(
      api,
      <ManageMembershipDialog kind="details" row={row} eligibleRoleIds={[membershipId]} onClose={() => {}} onDone={() => {}} />,
    )

    await screen.findByText(/Use this to fix a mistake/)
    fireEvent.mouseDown(await within(screen.getByRole('dialog')).findByRole('combobox', { name: 'Position' }))
    const options = await screen.findAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual(['Member', 'Team Leader (TL)'])
  })

  it.each([true, false])('the Manage membership panel offers Edit details only when allowed (%s)', async (allowed) => {
    const { api, rows } = await signInAs('lcvp')
    const row = bnmMember(rows)
    const ids = [row.roles[0].membershipId]
    let opened = false
    renderWithApi(
      api,
      <ManageMembershipPanel
        row={row}
        teamEligibleRoleIds={ids}
        termEligibleRoleIds={ids}
        canAddFunction={false}
        onClose={() => {}}
        onDone={() => {}}
        onAddFunction={() => {}}
        onEditDetails={allowed ? () => (opened = true) : undefined}
      />,
    )

    const button = await screen.findByRole('button', { name: /Edit details/ }).catch(() => null)
    expect(button !== null).toBe(allowed)
    if (button) {
      fireEvent.click(button)
      expect(opened).toBe(true)
    }
  })

  it.each([
    [{ endDate: '2026-09-01' }, /ask an admin/],
    [{ startDate: '2026-10-01' }, /in the future/],
  ])('refuses a past end or a future start, which would hide a current member (%o)', async (changes, message) => {
    const { api, rows } = await signInAs('lcvp') // today is 2026-09-22
    const membershipId = bnmMember(rows).roles[0].membershipId
    const result = await api.correctMemberDetails(membershipId, changes)
    expect(result.status).toBe('rejected')
    expect(result.status === 'rejected' && result.message).toMatch(message)
  })
})
