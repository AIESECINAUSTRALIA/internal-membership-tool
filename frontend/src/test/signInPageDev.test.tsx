/**
 * The sign-in page in local dev mode (VITE_AUTH_MODE=dev): one button per seeded
 * person, and no EXPA button.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import App from '../App'
import { AppProviders } from '../AppProviders'
import { createMockApi } from '../api/mock/mockApi'
import type { Api, DevPersona } from '../api/types'

const PEOPLE: DevPersona[] = [
  { email: 'ada@aiesec.net', fullName: 'Ada Lovelace', memberships: ['LC Vice President · oGV · MU'] },
  { email: 'grace@aiesec.net', fullName: 'Grace Hopper', memberships: ['LC President · MU'] },
]

function renderSignIn(people: DevPersona[], path = '/sign-in') {
  const signIn = vi.fn<Api['signIn']>().mockResolvedValue(undefined)
  const api: Api = {
    ...createMockApi(),
    getMe: async () => null,
    signInMethod: 'dev',
    signIn,
    listDevPersonas: async () => people,
  }
  render(
    <MemoryRouter initialEntries={[path]}>
      <AppProviders api={api}>
        <App />
      </AppProviders>
    </MemoryRouter>,
  )
  return { signIn }
}

describe('SignInPage in dev mode', () => {
  it('shows one button per person, with their memberships', async () => {
    renderSignIn(PEOPLE)

    expect(await screen.findByRole('button', { name: /Ada Lovelace/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Grace Hopper/ })).toBeInTheDocument()
    expect(screen.getByText('LC Vice President · oGV · MU')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign in with EXPA' })).not.toBeInTheDocument()
  })

  it('signs in as the person clicked', async () => {
    const { signIn } = renderSignIn(PEOPLE)

    fireEvent.click(await screen.findByRole('button', { name: /Grace Hopper/ }))

    await waitFor(() => expect(signIn).toHaveBeenCalledWith('grace@aiesec.net'))
  })

  it('explains what to do when nobody can sign in', async () => {
    renderSignIn([])

    expect(await screen.findByText(/No one can sign in/)).toBeInTheDocument()
  })
})

describe('Admin console sign-in in dev mode', () => {
  it('lists the same people and signs in as the one clicked', async () => {
    const { signIn } = renderSignIn(PEOPLE, '/admin/sign-in')

    fireEvent.click(await screen.findByRole('button', { name: /Ada Lovelace/ }))

    await waitFor(() => expect(signIn).toHaveBeenCalledWith('ada@aiesec.net'))
    expect(screen.queryByRole('button', { name: /^Sign in$/ })).not.toBeInTheDocument()
  })
})
