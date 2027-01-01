/**
 * Real sign-in (VITE_AUTH_MODE=expa): the Api wrapper on its own, then the whole app
 * with a fake backend. No network or browser navigation: `fetch` and `navigate`
 * are stand-ins for the real browser operations.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { act } from 'react'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'

import App from '../App'
import { AppProviders } from '../AppProviders'
import { meFromResponse, withExpaSession, type MeResponse } from '../api/expaSession'
import { createMockApi } from '../api/mock/mockApi'
import { POSITIONS } from '../api/mock/seed'
import { createSessionEvents } from '../api/sessionEvents'
import { isSafeReturnPath, rememberReturnTo, takeReturnTo } from '../auth/returnTo'
import { EXPA_STILL_SIGNED_IN } from '../auth/UseDifferentAccount'
import { SIGN_OUT_FAILED } from '../auth/useSignOut'

// ---------------------------------------------------------------------------
// Fakes
// ---------------------------------------------------------------------------

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const ACTIVE_LCVP: MeResponse = {
  email: 'ada@aiesec.net',
  person: { id: 7, full_name: 'Ada King Lovelace', preferred_name: null, aiesec_email: 'ada@aiesec.net' },
  memberships: [
    {
      id: 11,
      position: { key: 'lcvp', label: 'LC Vice President' },
      function: { key: 'ogv', label: 'Outgoing Global Volunteer' },
      lc: { id: 3, name: 'USYD', type: 'LC', state: 'NSW', active: true },
      team: { id: 5, name: 'oGV Team 1' },
      start_date: '2020-01-01',
      end_date: null,
    },
  ],
  permissions: [],
}

const NO_PERSON: MeResponse = { email: 'new@aiesec.net', person: null, memberships: [], permissions: [] }

/** An MC position an admin added on the Positions & functions screen: the mock's
 * position list has never heard of it. `/me` sends its settings from the database. */
const ADMIN_ADDED_POSITION = {
  key: 'mc_coordinator',
  label: 'MC Coordinator',
  level: 'mc' as const,
  rank: 5,
  canAddSameRank: false,
  presidential: false,
  homeChartScope: 'all' as const,
  holdsTeam: false,
}

/** An MCVP who may use the Admin console. */
const ACTIVE_ADMIN: MeResponse = {
  ...ACTIVE_LCVP,
  memberships: [
    {
      ...ACTIVE_LCVP.memberships[0],
      position: { key: 'mcvp', label: 'MC Vice President' },
      lc: { id: 1, name: 'MC', type: 'MC', state: null, active: true },
      team: null,
    },
  ],
  permissions: [{ resource: 'admin_console', action: 'view', scope: 'all' }],
}

function build(
  options: {
    signedIn?: boolean
    /** What `/me` answers while signed in. */
    me?: MeResponse
    /** What `/auth/logout` answers. 204 = signed out. */
    logoutStatus?: number
    fetch?: typeof fetch
  } = {},
) {
  let signedIn = options.signedIn ?? false
  const sessionEvents = createSessionEvents()
  const navigate = vi.fn<(url: string) => void>()

  const fetchFn = vi.fn(
    options.fetch ??
      (async (input: RequestInfo | URL) => {
        const url = String(input)

        if (url.endsWith('/api/v1/auth/logout')) {
          const status = options.logoutStatus ?? 204
          if (status === 204) {
            signedIn = false
            return new Response(null, { status })
          }
          return json(status, { detail: 'Invalid request origin' })
        }

        if (url.endsWith('/api/v1/me')) {
          return signedIn
            ? json(200, options.me ?? ACTIVE_LCVP)
            : json(401, { detail: 'Invalid or expired session' })
        }

        throw new Error(`Unexpected request: ${url}`)
      }),
  )

  const base = createMockApi({ latencyMs: 0 })

  const api = withExpaSession(base, {
    apiUrl: 'http://api.test/',
    fetch: fetchFn,
    navigate,
    getPositions: async () => POSITIONS,
    subscribeToSessionChanges: sessionEvents.subscribe,
  })

  return {
    api,
    base,
    fetchFn,
    navigate,
    sessionEvents,

    expireSession() {
      signedIn = false
      sessionEvents.notify()
    },
  }
}

beforeEach(() => sessionStorage.clear())

// ---------------------------------------------------------------------------
// meFromResponse
// ---------------------------------------------------------------------------

describe('meFromResponse', () => {
  it('maps the person, and takes positions from the reference data by key', () => {
    const me = meFromResponse(ACTIVE_LCVP, POSITIONS)

    expect(me.person).toEqual({
      id: '7',
      firstName: 'Ada',
      lastName: 'King Lovelace',
      email: 'ada@aiesec.net',
    })
    expect(me.memberships).toEqual([
      {
        id: '11',
        position: POSITIONS.find((p) => p.key === 'lcvp'),
        function: { key: 'ogv', label: 'Outgoing Global Volunteer' },
        lc: { id: '3', name: 'USYD', type: 'lc', state: 'NSW', active: true },
        team: { id: '5', name: 'oGV Team 1' },
        startDate: '2020-01-01',
        endDate: null,
        // Not sent by this response: an older backend reads as "not primary".
        isPrimary: false,
      },
    ])
    expect(me.permissions).toEqual([])
  })

  it('uses the position settings the backend sends, so a position an admin added works', () => {
    const body: MeResponse = {
      ...ACTIVE_LCVP,
      memberships: [{ ...ACTIVE_LCVP.memberships[0], position: ADMIN_ADDED_POSITION }],
    }

    // An empty fallback list: nothing can come from the mock.
    const [membership] = meFromResponse(body, []).memberships

    expect(membership.position).toEqual(ADMIN_ADDED_POSITION)
  })

  it('prefers the backend settings over the fallback list for a known key', () => {
    const lcvpWithNewRank = { ...POSITIONS.find((p) => p.key === 'lcvp')!, rank: 9 }
    const body: MeResponse = {
      ...ACTIVE_LCVP,
      memberships: [{ ...ACTIVE_LCVP.memberships[0], position: lcvpWithNewRank }],
    }

    const [membership] = meFromResponse(body, POSITIONS).memberships

    expect(membership.position.rank).toBe(9)
  })

  it('prefers the preferred name as first name', () => {
    const me = meFromResponse(
      { ...ACTIVE_LCVP, person: { ...ACTIVE_LCVP.person!, preferred_name: 'Addy' } },
      POSITIONS,
    )
    expect(me.person.firstName).toBe('Addy')
  })

  it('gives an unknown position the most restrictive defaults', () => {
    const body: MeResponse = {
      ...ACTIVE_LCVP,
      memberships: [
        {
          ...ACTIVE_LCVP.memberships[0],
          position: { key: 'mystery', label: 'Mystery' },
          lc: { id: 1, name: 'MC', type: 'MC', state: null, active: true },
        },
      ],
    }
    const [membership] = meFromResponse(body, POSITIONS).memberships
    expect(membership.position).toEqual({
      key: 'mystery',
      label: 'Mystery',
      level: 'mc',
      rank: 0,
      canAddSameRank: false,
      presidential: false,
      homeChartScope: 'team',
      holdsTeam: false,
    })
    expect(membership.lc.type).toBe('mc')
  })

  it('still returns a person, with no memberships, when the email matched nobody', () => {
    const me = meFromResponse(NO_PERSON, POSITIONS)
    expect(me.person).toEqual({ id: '', firstName: 'new', lastName: '', email: 'new@aiesec.net' })
    expect(me.memberships).toEqual([])
  })
})

// ---------------------------------------------------------------------------
// withExpaSession
// ---------------------------------------------------------------------------

describe('withExpaSession', () => {
  it('says it signs in with EXPA', () => {
    expect(build().api.signInMethod).toBe('expa')
    expect(createMockApi().signInMethod).toBeUndefined()
  })

  it('checks the backend even when the browser has no session', async () => {
    const { api, fetchFn } = build()

    expect(await api.getMe()).toBeNull()
    expect(fetchFn).toHaveBeenCalledWith('http://api.test/api/v1/me', {
      credentials: 'same-origin',
      cache: 'no-store',
    })
  })

  it('loads the authenticated person using the session cookie', async () => {
    const { api, fetchFn } = build({ signedIn: true })

    const me = await api.getMe()

    expect(me?.person.email).toBe('ada@aiesec.net')
    expect(fetchFn).toHaveBeenCalledWith('http://api.test/api/v1/me', {
      credentials: 'same-origin',
      cache: 'no-store',
    })
  })

  it('takes positions from getPositions, so sign-in never depends on reference data', async () => {
    const base = {
      ...createMockApi({ latencyMs: 0 }),
      getReferenceData: vi.fn(() =>
        Promise.reject(new Error('GET /api/v1/reference → 500')),
      ),
    }

    const api = withExpaSession(base, {
      apiUrl: 'http://api.test/',
      fetch: vi.fn(async () => json(200, ACTIVE_LCVP)),
      getPositions: async () => POSITIONS,
    })

    const me = await api.getMe()

    expect(me?.memberships[0].position.key).toBe(
      ACTIVE_LCVP.memberships[0].position.key,
    )
    expect(base.getReferenceData).not.toHaveBeenCalled()
  })

  it('does not read the fallback positions when /me sends the settings', async () => {
    const getPositions = vi.fn(async () => POSITIONS)
    const body: MeResponse = {
      ...ACTIVE_LCVP,
      memberships: [{ ...ACTIVE_LCVP.memberships[0], position: ADMIN_ADDED_POSITION }],
    }
    const api = withExpaSession(createMockApi({ latencyMs: 0 }), {
      apiUrl: '',
      fetch: vi.fn(async () => json(200, body)),
      getPositions,
    })

    const me = await api.getMe()

    expect(me?.memberships[0].position).toEqual(ADMIN_ADDED_POSITION)
    expect(getPositions).not.toHaveBeenCalled()
  })

  it('returns null on 401 without making a logout request', async () => {
    const { api, fetchFn } = build({
      fetch: async () => json(401, {}),
    })

    expect(await api.getMe()).toBeNull()
    expect(fetchFn).toHaveBeenCalledOnce()
  })

  it.each([403, 500])('throws on HTTP %i', async (status) => {
    const { api } = build({
      fetch: async () => json(status, {}),
    })

    await expect(api.getMe()).rejects.toThrow(String(status))
  })

  it('starts EXPA sign-in through browser navigation', async () => {
    const { api, navigate, fetchFn } = build()

    await api.signIn()

    expect(navigate).toHaveBeenCalledWith(
      'http://api.test/api/v1/auth/login',
    )
    expect(fetchFn).not.toHaveBeenCalled()
  })

  it('uses a relative login URL for same-origin deployments', async () => {
    const navigate = vi.fn()
    const api = withExpaSession(createMockApi(), {
      apiUrl: '',
      navigate,
    })

    await api.signIn()

    expect(navigate).toHaveBeenCalledWith('/api/v1/auth/login')
  })

  it('revokes the session through the backend on sign-out', async () => {
    const { api, fetchFn } = build({ signedIn: true })

    await api.signOut()

    expect(fetchFn).toHaveBeenCalledWith(
      'http://api.test/api/v1/auth/logout',
      {
        method: 'POST',
        credentials: 'same-origin',
      },
    )

    expect(await api.getMe()).toBeNull()
  })

  it('throws when the backend cannot complete sign-out', async () => {
    const { api } = build({
      fetch: async () => json(500, {}),
    })

    await expect(api.signOut()).rejects.toThrow('500')
  })

  it('reports session changes and supports unsubscribing', () => {
    const { api, sessionEvents } = build()
    const listener = vi.fn()
    const unsubscribe = api.onSessionChange!(listener)

    sessionEvents.notify()
    expect(listener).toHaveBeenCalledOnce()

    unsubscribe()
    sessionEvents.notify()
    expect(listener).toHaveBeenCalledOnce()
  })

  it('keeps every non-session method from the wrapped Api', () => {
    const { api, base } = build()

    expect(api.getReferenceData).toBe(base.getReferenceData)
    expect(api.listMembers).toBe(base.listMembers)
  })
})

// ---------------------------------------------------------------------------
// The whole app in EXPA mode
// ---------------------------------------------------------------------------

function renderApp(options: Parameters<typeof build>[0], path = '/') {
  const built = build(options)
  render(
    <MemoryRouter initialEntries={[path]}>
      <AppProviders api={built.api}>
        <App />
      </AppProviders>
    </MemoryRouter>,
  )
  return built
}

describe('the app with EXPA sign-in', () => {
  it('shows only a "Sign in with EXPA" button when signed out', async () => {
    const { navigate } = renderApp({}, '/membership')

    const button = await screen.findByRole('button', {
      name: 'Sign in with EXPA',
    })

    expect(screen.queryByRole('button', { name: 'Sign in' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Development sign-in/)).not.toBeInTheDocument()

    fireEvent.click(button)

    await waitFor(() =>
      expect(navigate).toHaveBeenCalledWith(
        'http://api.test/api/v1/auth/login',
      ),
    )
  })

  it('lands an allocated person on the homepage', async () => {
    renderApp({ signedIn: true }, '/sign-in')

    expect(await screen.findByRole('heading', { name: 'Home' })).toBeInTheDocument()
    expect(screen.getByText('Welcome back, Ada.')).toBeInTheDocument()
  })

  it('denies by default when the server grants no permissions', async () => {
    renderApp({ signedIn: true }, '/membership')

    expect(
      await screen.findByRole('heading', { name: 'Page not available' }),
    ).toBeInTheDocument()

    expect(
      screen.getByRole('navigation', { name: 'Main' }),
    ).not.toHaveTextContent('Membership')
  })

  it('shows an error, not an endless spinner, where page data is still mock-only', async () => {
    const withPermissions: MeResponse = {
      ...ACTIVE_LCVP,
      permissions: [{ resource: 'membership', action: 'view', scope: 'lc' }],
    }

    renderApp(
      { fetch: async () => json(200, withPermissions) },
      '/membership',
    )

    expect(
      await screen.findByRole('heading', { name: 'Membership' }),
    ).toBeInTheDocument()

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The member list could not be loaded',
    )
  })

  it('shows the not-allocated page when an existing session has no active membership', async () => {
    renderApp({
      fetch: async () =>
        json(200, { ...ACTIVE_LCVP, memberships: [], permissions: [] }),
    })

    expect(
      await screen.findByRole('heading', {
        name: 'You have not been allocated yet, please contact someone in your EB or MC',
      }),
    ).toBeInTheDocument()
  })

  it.each([
    ['denied', 'Sign-in was cancelled. Please try again.'],
    ['expired', 'Your sign-in attempt expired. Please try again.'],
    ['expa', 'We could not reach EXPA. Please try again in a moment.'],
    ['domain', 'Please sign in with your AIESEC account.'],
    [
      'not_allocated',
      'You have not been allocated yet, please contact someone in your EB or MC',
    ],
    ['unknown', 'Sign-in failed. Please try again.'],
  ])('explains callback failure: %s', async (code, message) => {
    renderApp({}, `/sign-in?error=${code}`)

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(
      screen.getByRole('button', { name: 'Sign in with EXPA' }),
    ).toBeInTheDocument()
  })

  it('sends someone with an expired session back to sign-in', async () => {
    renderApp({
      fetch: async () => json(401, {}),
    })

    expect(
      await screen.findByRole('button', { name: 'Sign in with EXPA' }),
    ).toBeInTheDocument()

    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says so when the backend cannot be reached', async () => {
    renderApp({
      fetch: async () => Promise.reject(new TypeError('Failed to fetch')),
    })

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'could not check your sign-in',
    )
  })

  it('returns to sign-in when an active session expires or is revoked', async () => {
    const { expireSession } = renderApp({ signedIn: true })

    expect(await screen.findByRole('heading', { name: 'Home' })).toBeInTheDocument()

    act(() => expireSession())

    expect(
      await screen.findByRole('button', { name: 'Sign in with EXPA' }),
    ).toBeInTheDocument()
  })

  it('signs out from the profile menu and returns to sign-in', async () => {
    const { fetchFn } = renderApp({ signedIn: true })

    fireEvent.click(
      await screen.findByRole('button', { name: 'Open profile menu' }),
    )
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }))

    expect(
      await screen.findByRole('button', { name: 'Sign in with EXPA' }),
    ).toBeInTheDocument()

    expect(fetchFn).toHaveBeenCalledWith(
      'http://api.test/api/v1/auth/logout',
      {
        method: 'POST',
        credentials: 'same-origin',
      },
    )
  })

  it('keeps you signed in, and says so, when the backend cannot sign you out', async () => {
    renderApp({ signedIn: true, logoutStatus: 403 })

    fireEvent.click(await screen.findByRole('button', { name: 'Open profile menu' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }))

    // Home may show an alert of its own (its numbers can't load here), so find this one by text.
    expect((await screen.findByText(SIGN_OUT_FAILED)).closest('[role="alert"]')).not.toBeNull()
    expect(screen.getByRole('heading', { name: 'Home' })).toBeInTheDocument()
  })

  it('shows the error on the not-allocated page when sign-out fails', async () => {
    renderApp({
      signedIn: true,
      me: { ...ACTIVE_LCVP, memberships: [], permissions: [] },
      logoutStatus: 500,
    })

    fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(SIGN_OUT_FAILED)
  })

  it('forgets an abandoned Admin console sign-in when signing in to the main app', async () => {
    rememberReturnTo('/admin')
    renderApp({}, '/sign-in')

    fireEvent.click(await screen.findByRole('button', { name: 'Sign in with EXPA' }))

    await waitFor(() => expect(takeReturnTo()).toBeNull())
  })
})

// ---------------------------------------------------------------------------
// The Admin console with EXPA sign-in
// ---------------------------------------------------------------------------

describe('the Admin console with EXPA sign-in', () => {
  it('offers EXPA sign-in and asks to come back to the console', async () => {
    const { navigate } = renderApp({}, '/admin/sign-in')

    expect(await screen.findByRole('heading', { name: 'Admin console' })).toBeInTheDocument()
    expect(screen.queryByText(/Development sign-in/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Google/)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Sign in with EXPA' }))

    await waitFor(() => expect(navigate).toHaveBeenCalledWith('http://api.test/api/v1/auth/login'))
    expect(takeReturnTo()).toBe('/admin')
  })

  it('brings an admin back to the console after EXPA returns them to /', async () => {
    // What the sign-in button remembered before the browser left for EXPA.
    rememberReturnTo('/admin')
    renderApp({ signedIn: true, me: ACTIVE_ADMIN }, '/')

    // The console's own navigation: the main app has no such landmark. (The main
    // app's Home shows for a moment first, while the redirect happens.)
    expect(await screen.findByRole('navigation', { name: 'Admin console' })).toBeInTheDocument()
    expect(takeReturnTo()).toBeNull()
  })

  it('still checks the permission: no admin_console, no console', async () => {
    rememberReturnTo('/admin')
    renderApp({ signedIn: true, me: ACTIVE_LCVP }, '/')

    expect(await screen.findByText(/have access to the admin console/)).toBeInTheDocument()
  })

  it('shows a failed EXPA sign-in on the admin sign-in page', async () => {
    rememberReturnTo('/admin')
    // Where the backend sends every failed sign-in.
    renderApp({}, '/sign-in?error=domain')

    expect(await screen.findByRole('heading', { name: 'Admin console' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Please sign in with your AIESEC account.')
  })

  it('leaves the main sign-in page alone when the attempt started there', async () => {
    renderApp({}, '/sign-in?error=domain')

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Please sign in with your AIESEC account.')
  })
})

// ---------------------------------------------------------------------------
// returnTo
// ---------------------------------------------------------------------------

describe('signing out of EXPA too', () => {
  /** Stands in for the small window. Like a real one, its address can't be read once it
   * shows another site, which is how the app knows EXPA has answered. */
  function fakeWindow() {
    const state = { onExpa: false, address: 'about:blank' }
    const fake = {
      close: vi.fn(),
      closed: false,
      document: document.implementation.createHTMLDocument(),
      location: {
        replace: vi.fn(),
        get href() {
          if (state.onExpa) throw new DOMException('cross-origin', 'SecurityError')
          return state.address
        },
      },
    }
    const open = vi.spyOn(window, 'open').mockReturnValue(fake as unknown as Window)
    onTestFinished(() => open.mockRestore())
    return {
      fake,
      open,
      expaAnswers: () => (state.onExpa = true),
      showsOurPage: (address: string) => (state.address = address),
    }
  }

  const clickSignOut = async () => {
    fireEvent.click(await screen.findByRole('button', { name: 'Open profile menu' }))
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }))
  }

  it('opens EXPA sign-out in a small window, and closes it once EXPA has answered', async () => {
    const { fake, open, expaAnswers } = fakeWindow()
    renderApp({ signedIn: true })
    await clickSignOut()

    expect(open).toHaveBeenCalledTimes(1) // in the click itself, or browsers block it
    await screen.findByRole('button', { name: 'Sign in with EXPA' })
    expect(fake.location.replace).toHaveBeenCalledWith('http://api.test/api/v1/auth/expa-sign-out')
    expect(fake.close).not.toHaveBeenCalled()

    expaAnswers()
    await waitFor(() => expect(fake.close).toHaveBeenCalled())
    expect(screen.queryByText(EXPA_STILL_SIGNED_IN)).toBeNull()
  })

  it('closes the window when EXPA sends it back to our own site', async () => {
    const { fake, showsOurPage } = fakeWindow()
    renderApp({ signedIn: true })
    await clickSignOut()
    await screen.findByRole('button', { name: 'Sign in with EXPA' })

    showsOurPage(`${window.location.origin}/sign-in`)
    await waitFor(() => expect(fake.close).toHaveBeenCalled())
  })

  it('leaves the window open when our own sign-out address shows an error', async () => {
    const { fake, showsOurPage } = fakeWindow()
    renderApp({ signedIn: true })
    await clickSignOut()
    await screen.findByRole('button', { name: 'Sign in with EXPA' })

    showsOurPage('http://api.test/api/v1/auth/expa-sign-out')
    await new Promise((resolve) => setTimeout(resolve, 350)) // a few checks go by
    expect(fake.close).not.toHaveBeenCalled()
  })

  it('leaves EXPA alone when our own sign-out fails', async () => {
    const { fake } = fakeWindow()
    renderApp({ signedIn: true, logoutStatus: 500 })
    await clickSignOut()

    await screen.findByText(SIGN_OUT_FAILED)
    expect(fake.location.replace).not.toHaveBeenCalled()
    expect(fake.close).toHaveBeenCalled()
  })

  it('warns on the sign-in page when the browser blocks the window', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    onTestFinished(() => open.mockRestore())
    renderApp({ signedIn: true })
    await clickSignOut()

    expect(await screen.findByText(EXPA_STILL_SIGNED_IN)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Use a different account/ })).toBeInTheDocument()
  })
})

describe('Use a different account', () => {
  const signInPages = ['/sign-in', '/admin/sign-in']

  it.each(signInPages)('is not on the normal sign-in page %s', async (path) => {
    renderApp({}, path)

    await screen.findByRole('button', { name: 'Sign in with EXPA' })
    expect(screen.queryByRole('link', { name: /Use a different account/ })).toBeNull()
  })

  it.each(signInPages)('signs out of EXPA in a new tab, after a failed sign-in on %s', async (path) => {
    renderApp({}, `${path}?error=not_allocated`)

    const link = await screen.findByRole('link', { name: /Use a different account/ })
    expect(link).toHaveAttribute('href', 'http://api.test/api/v1/auth/expa-sign-out')
    expect(link).toHaveAttribute('target', '_blank')
    expect(screen.queryByText(/Close that tab/)).toBeNull()

    fireEvent.click(link)
    expect(screen.getByText(/Close that tab/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign in with EXPA' })).toBeEnabled()
  })

  it('is not offered with mock sign-in, which has no EXPA account', async () => {
    render(
      <MemoryRouter initialEntries={['/sign-in']}>
        <AppProviders api={createMockApi({ latencyMs: 0 })}>
          <App />
        </AppProviders>
      </MemoryRouter>,
    )
    await screen.findByRole('button', { name: 'Sign in' })
    expect(screen.queryByRole('link', { name: /Use a different account/ })).toBeNull()
  })
})

describe('returnTo', () => {
  it.each(['/admin', '/admin/people', '/'])('accepts the app path %s', (path) => {
    expect(isSafeReturnPath(path)).toBe(true)
  })

  it.each(['//evil.example', '/\\evil.example', 'https://evil.example', 'admin'])(
    'refuses %s, which is not a path inside this app',
    (path) => {
      expect(isSafeReturnPath(path)).toBe(false)
    },
  )

  it('is used once, then forgotten', () => {
    rememberReturnTo('/admin')

    expect(takeReturnTo()).toBe('/admin')
    expect(takeReturnTo()).toBeNull()
  })

  it('never stores an unsafe path', () => {
    rememberReturnTo('//evil.example')

    expect(takeReturnTo()).toBeNull()
  })
})
