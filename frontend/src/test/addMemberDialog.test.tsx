/**
 * Add member: presidents have no function (Tech Lead, 2026-12-24).
 *
 * An LCP or MCP is stored with no function, as in the data model and the backend
 * (`function_for_position`). So when the chosen position is presidential the form
 * has no Function field, and it sends `functionKey: null`.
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
        />
      </AppProviders>
    </MemoryRouter>,
  )
  return { addMember }
}

async function choosePosition(name: RegExp) {
  const dialog = await screen.findByRole('dialog')
  fireEvent.mouseDown(within(dialog).getByRole('combobox', { name: /position/i }))
  fireEvent.click(await screen.findByRole('option', { name }))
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
