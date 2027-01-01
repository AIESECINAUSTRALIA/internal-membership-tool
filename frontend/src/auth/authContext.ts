import { createContext, useContext } from 'react'

import type { Actor } from './permissions'
import type { Me } from '../api/types'

export interface SignInOptions {
  /** EXPA only: where to go once the browser comes back signed in, e.g. `/admin`.
   * Left out: the person lands on `/`. See `auth/returnTo.ts`. */
  returnTo?: string
  /** Local dev sign-in only: the seeded person to sign in as. */
  asEmail?: string
}

export interface AuthState {
  /** 'loading' until the first `getMe()` answers. */
  status: 'loading' | 'ready'
  /** The signed-in person, or null when signed out or the session expired (§2A.3). */
  me: Me | null
  /** Derived from `me`: their ACTIVE memberships. Null when signed out. */
  actor: Actor | null
  /** False when signed in but with no active membership: sees the not-allocated page (§9). */
  allocated: boolean
  /** Why the last sign-in attempt failed (e.g. not an AIESEC account), shown on the
   * sign-in page. Null when there is nothing to report. */
  error: string | null
  signIn: (options?: SignInOptions) => Promise<void>
  /** Throws if the backend could not end the session: use `useSignOut`, which shows
   * an error instead of silently leaving the person signed in. */
  signOut: () => Promise<void>
  /** Signed out here, and about to leave for EXPA to sign out there too. The sign-in pages
   * show `LeavingForExpa` instead of their button. */
  leavingForExpa: boolean
  /** Replace `me` after an edit, so every page sees the new values. */
  setMe: (me: Me) => void
}

export const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>')
  return value
}
