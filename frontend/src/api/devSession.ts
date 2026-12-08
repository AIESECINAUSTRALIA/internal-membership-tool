/**
 * Local dev sign-in (VITE_AUTH_MODE=dev, docs/auth.md "Local dev sign-in").
 *
 * Sign in to the real backend as any seeded person, picked from a list, without
 * EXPA. Everything after sign-in (the session cookie, `/me`, sign-out) is the real
 * EXPA session from `expaSession.ts`, so the app behaves exactly as it will for
 * real people.
 *
 * Laptop only: the backend's endpoints exist only with DEV_LOGIN_ENABLED=true, which
 * it refuses to start with off localhost, and production builds never pick 'dev'
 * (`authMode.ts`).
 */
import type { Api, DevPersona } from './types'

export interface DevSessionOptions {
  /** The API origin. '' = same origin (the Vite proxy locally). */
  apiUrl: string
  fetch?: typeof fetch
}

/** GET /api/v1/auth/dev-personas, exactly as the backend sends it. */
interface DevPersonaResponse {
  email: string
  full_name: string
  memberships: string[]
}

/** Replaces sign-in on an EXPA-session Api with "sign in as this seeded person". */
export function withDevSession(base: Api, options: DevSessionOptions): Api {
  const apiUrl = options.apiUrl.replace(/\/+$/, '')
  const fetcher = options.fetch ?? globalThis.fetch

  return {
    ...base,
    signInMethod: 'dev',

    async signIn(asEmail?: string) {
      const response = await fetcher(`${apiUrl}/api/v1/auth/dev-login`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: asEmail ?? '' }),
      })

      if (response.status === 403) {
        throw new Error('not_allocated')
      }
      if (!response.ok) {
        throw new Error(`Dev sign-in failed (${response.status})`)
      }
    },

    async listDevPersonas(): Promise<DevPersona[]> {
      const response = await fetcher(`${apiUrl}/api/v1/auth/dev-personas`, {
        credentials: 'same-origin',
        cache: 'no-store',
      })

      if (!response.ok) {
        throw new Error(`Could not load dev personas (${response.status})`)
      }

      const body: DevPersonaResponse[] = await response.json()
      return body.map((person) => ({
        email: person.email,
        fullName: person.full_name,
        memberships: person.memberships,
      }))
    },
  }
}
