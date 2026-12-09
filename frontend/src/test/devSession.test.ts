/**
 * Local dev sign-in (VITE_AUTH_MODE=dev, docs/auth.md): the Api wrapper on its own,
 * with a fake `fetch`. Sign-in posts an email; everything else is the EXPA session.
 */
import { describe, expect, it, vi } from 'vitest'

import { withDevSession } from '../api/devSession'
import { withExpaSession } from '../api/expaSession'
import { createMockApi } from '../api/mock/mockApi'

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function build(response: Response) {
  const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(response)
  const expa = withExpaSession(createMockApi(), { apiUrl: '', fetch, navigate: vi.fn() })
  return { fetch, api: withDevSession(expa, { apiUrl: '', fetch }) }
}

describe('withDevSession', () => {
  it('says it is the dev sign-in', () => {
    expect(build(new Response(null, { status: 204 })).api.signInMethod).toBe('dev')
  })

  it('signs in by posting the chosen email', async () => {
    const { api, fetch } = build(new Response(null, { status: 204 }))

    await api.signIn('ada@aiesec.net')

    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/api/v1/auth/dev-login')
    expect(init?.method).toBe('POST')
    expect(init?.credentials).toBe('same-origin')
    expect(JSON.parse(String(init?.body))).toEqual({ email: 'ada@aiesec.net' })
  })

  it('rejects with not_allocated when the backend refuses', async () => {
    const { api } = build(json(403, { detail: 'not_allocated' }))

    await expect(api.signIn('nobody@aiesec.net')).rejects.toThrow('not_allocated')
  })

  it('rejects with the status for any other failure', async () => {
    const { api } = build(json(404, { detail: 'Not Found' }))

    await expect(api.signIn('ada@aiesec.net')).rejects.toThrow('Dev sign-in failed (404)')
  })

  it('lists the people you can sign in as', async () => {
    const { api, fetch } = build(
      json(200, [{ email: 'ada@aiesec.net', full_name: 'Ada', memberships: ['LCVP · oGV · MU'] }]),
    )

    const personas = await api.listDevPersonas?.()

    expect(fetch.mock.calls[0][0]).toBe('/api/v1/auth/dev-personas')
    expect(personas).toEqual([{ email: 'ada@aiesec.net', fullName: 'Ada', memberships: ['LCVP · oGV · MU'] }])
  })

  it('keeps the EXPA session for who is signed in', async () => {
    const { api, fetch } = build(json(401, { detail: 'Not signed in' }))

    expect(await api.getMe()).toBeNull()
    expect(fetch.mock.calls[0][0]).toBe('/api/v1/me')
  })
})
