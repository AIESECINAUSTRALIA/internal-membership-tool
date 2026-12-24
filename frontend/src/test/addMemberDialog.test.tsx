/**
 * Add member (Tech Lead, 2026-12-24):
 * - Presidents have no function. An LCP or MCP is stored with no function, as in the
 *   data model and the backend (`function_for_position`), so the form shows no
 *   Function field for them and sends `functionKey: null`.
 * - First and last name are asked up front, not after pressing Add.
 * - An LCVP or LCP serves a whole LC year, so "YY (full year)" is preselected for them.
 */
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { Me } from '../api/types'
import { actorFromMe } from '../auth/permissions'
import { AddMemberDialog } from '../features/membership/AddMemberDialog'

const TODAY = '2026-09-22'

async function openAs(persona: 'lcp' | 'lcvp') {
  const api = createMockApi({ persona, latencyMs: 0, today: () => TODAY })
  await api.signIn()
  const me = (await api.getMe()) as Me
  const reference = await api.getReferenceData()
  const addMember = vi.spyOn(api, 'addMember')
  const terms = reference.terms
  render(
    <MemoryRouter>
      <AppProviders api={api}>
        <AddMemberDialog
          open
          reference={reference}
          actor={actorFromMe(me, TODAY)}
          permissions={me.permissions}
          onClose={() => {}}
          onAdded={() => {}}
          today={TODAY}
        />
      </AppProviders>
    </MemoryRouter>,
  )
  return { addMember, terms }
}

async function choose(label: RegExp, name: RegExp) {
  const dialog = await screen.findByRole('dialog')
  fireEvent.mouseDown(within(dialog).getByRole('combobox', { name: label }))
  fireEvent.click(await screen.findByRole('option', { name }))
}

const choosePosition = (name: RegExp) => choose(/position/i, name)

function fillNames() {
  fireEvent.change(screen.getByLabelText(/First name/), { target: { value: 'Nova' } })
  fireEvent.change(screen.getByLabelText(/Last name/), { target: { value: 'Zed' } })
}

/** What an MUI date field shows (its hidden input holds the typed value). */
function dateShown(label: string) {
  return (screen.getByRole('group', { name: label }).parentElement!.querySelector('input') as HTMLInputElement).value
}

/** Types a whole date into an MUI date field, the way a paste would. */
function setDate(label: string, ddmmyyyy: string) {
  const group = screen.getByRole('group', { name: label })
  fireEvent.change(group.parentElement!.querySelector('input')!, { target: { value: ddmmyyyy } })
}

beforeEach(() => sessionStorage.clear())

describe('Add member for a president', () => {
  it('shows no Function field and sends functionKey null', async () => {
    const { addMember } = await openAs('lcp')
    await choosePosition(/LC President/)

    expect(within(screen.getByRole('dialog')).queryByRole('combobox', { name: /function/i })).toBeNull()

    fireEvent.change(screen.getByLabelText(/AIESEC email/), { target: { value: 'next.lcp@aiesec.example' } })
    fillNames()
    setDate('Start date', '22/09/2026')
    setDate('End date', '31/12/2026')
    fireEvent.click(screen.getByRole('button', { name: 'Add member' }))

    await waitFor(() => expect(addMember).toHaveBeenCalled())
    expect(addMember.mock.calls[0][0]).toMatchObject({ positionKey: 'lcp', functionKey: null })
  })

  it('still asks for a function for other positions', async () => {
    await openAs('lcvp')
    await choosePosition(/^Member/)

    expect(within(screen.getByRole('dialog')).getByRole('combobox', { name: /function/i })).toBeInTheDocument()
  })
})

describe('Add member: names up front', () => {
  it('shows first and last name before Add, and asks for them if left empty', async () => {
    const { addMember } = await openAs('lcvp')

    expect(screen.getByLabelText(/First name/)).toBeInTheDocument()
    expect(screen.getByLabelText(/Last name/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Add member' }))
    expect(await screen.findByText('Enter their first and last name.')).toBeInTheDocument()
    expect(addMember).not.toHaveBeenCalled()
  })
})

describe('Add member: full-year terms for VPs and LCPs', () => {
  it('preselects the LC year for an LC Vice President and sends its first half as the term', async () => {
    const { addMember, terms } = await openAs('lcp')
    const first = terms.find((t) => t.name === '26.1')!
    const second = terms.find((t) => t.name === '26.2')!

    await choosePosition(/LC Vice President/)

    expect(within(screen.getByRole('dialog')).getByRole('combobox', { name: /term/i })).toHaveTextContent('26 (full year)')
    expect(dateShown('End date')).toBe(second.endDate.split('-').reverse().join('/'))

    await choose(/function/i, /oGV/)
    fireEvent.change(screen.getByLabelText(/AIESEC email/), { target: { value: 'new.vp@aiesec.example' } })
    fillNames()
    fireEvent.click(screen.getByRole('button', { name: 'Add member' }))

    await waitFor(() => expect(addMember).toHaveBeenCalled())
    expect(addMember.mock.calls[0][0]).toMatchObject({
      positionKey: 'lcvp', termId: first.id, startDate: first.startDate, endDate: second.endDate,
      firstName: 'Nova', lastName: 'Zed',
    })
  })

  it('leaves the term empty for a Member', async () => {
    await openAs('lcp')
    await choosePosition(/^Member/)

    expect(within(screen.getByRole('dialog')).getByRole('combobox', { name: /term/i })).not.toHaveTextContent('full year')
    expect(dateShown('End date')).toBe('')
  })
})
