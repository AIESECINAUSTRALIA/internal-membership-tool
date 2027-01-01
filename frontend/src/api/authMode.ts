/**
 * Which sign-in the app uses (docs/auth.md).
 *
 * - `expa`: real EXPA sign-in, using the backend's server-side session.
 * - `mock`: the development sign-in button and personas. Never real access.
 * - `dev`: the real backend, signed in as a seeded person picked from a list
 *   (`api/devSession.ts`). Needs DEV_LOGIN_ENABLED=true on a localhost backend.
 *
 * Spec §2A.3: mock sign-in must be off in every deployed environment.
 * Production builds always use EXPA. The dev server and tests default
 * to mock unless VITE_AUTH_MODE=expa or dev is explicitly set.
 */
export type AuthMode = 'mock' | 'expa' | 'dev'

export function pickAuthMode(env: {
  VITE_AUTH_MODE?: string
  PROD: boolean
}): AuthMode {
  if (env.PROD) return 'expa'
  if (env.VITE_AUTH_MODE === 'expa') return 'expa'
  if (env.VITE_AUTH_MODE === 'dev') return 'dev'
  return 'mock'
}
