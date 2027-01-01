import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { useApi } from '../api/ApiContext'
import type { Api, Me } from '../api/types'
import { AuthContext, type AuthState, type SignInOptions } from './authContext'
import { actorFromMe, hasActiveMembership } from './permissions'
import { rememberReturnTo } from './returnTo'
import { todayIso } from './today'

/**
 * Holds the signed-in person for the whole app. Everything else (nav, guards, page
 * actions) is derived from this one `me` payload, so the UI always agrees with what
 * the server resolved (§2A.9).
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const api = useApi()
  const [me, setMe] = useState<Me | null>(null)
  const [status, setStatus] = useState<AuthState['status']>('loading')
  const [error, setError] = useState<string | null>(null)
  const [leavingForExpa, setLeavingForExpa] = useState(false)
  // Several loads can overlap (page load + "signed in" event). Only the newest one wins:
  // each load takes a ticket, and a result is applied only if its ticket is still the latest.
  const latestTicket = useRef(0)
  const reload = useRef<() => Promise<void>>(async () => {})

  useEffect(() => {
    let mounted = true
    const load = async () => {
      const ticket = ++latestTicket.current
      const { result, failure } = await fetchMe(api)
      if (!mounted || ticket !== latestTicket.current) return
      setMe(result)
      // A later "signed out" event loads `null` without an error: keep the message until
      // the person tries again, or actually gets in.
      if (failure || result) setError(failure)
      setStatus('ready')
    }
    reload.current = load
    void load()

    // Several API calls can fail with 401 at once (e.g. a page loading three things
    // after the session expired). One re-check is enough, so ignore the rest while
    // one is running.
    let checkingSession = false
    const unsubscribe = api.onSessionChange?.(() => {
      if (checkingSession) return
      checkingSession = true
      void load().finally(() => {
        checkingSession = false
      })
    })
    return () => {
      mounted = false
      unsubscribe?.()
    }
  }, [api])

  // Back can restore the page exactly as it was left, which would be stuck on "Signing you
  // out…". `persisted` means that is what happened.
  useEffect(() => {
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) setLeavingForExpa(false)
    }
    window.addEventListener('pageshow', onPageShow)
    return () => window.removeEventListener('pageshow', onPageShow)
  }, [])

  const signIn = useCallback(
    async (options?: SignInOptions) => {
      setError(null)

      if (api.signInMethod === 'expa') {
        // EXPA sign-in leaves the page, and the backend always sends the browser
        // back to `/`. Write down where to go instead (auth/returnTo.ts); null
        // clears a path left over from an earlier, abandoned attempt.
        rememberReturnTo(options?.returnTo ?? null)
        await api.signIn()
        // The session is loaded when the browser comes back.
        return
      }

      // Mock and dev sign-in happen without leaving the page.
      await api.signIn(options?.asEmail)
      await reload.current()
    },
    [api],
  )

  /** Throws when the backend could not end the session. The person then stays
   * signed in, so callers show an error (see `auth/useSignOut.ts`).
   *
   * With real sign-in, the sign-in page then takes the browser to EXPA to sign out there too
   * (`LeavingForExpa`). Otherwise the next person at the same computer could sign in as
   * them without a password. */
  const signOut = useCallback(async () => {
    await api.signOut()
    setLeavingForExpa(Boolean(api.signOutOfExpa))
    latestTicket.current++ // a load still in flight must not sign the person back in
    setMe(null)
    setError(null)
    setStatus('ready')
  }, [api])

  const value = useMemo<AuthState>(() => {
    const today = todayIso()
    return {
      status,
      me,
      actor: me ? actorFromMe(me, today) : null,
      allocated: me ? hasActiveMembership(me, today) : false,
      error,
      signIn,
      signOut,
      leavingForExpa,
      setMe,
    }
  }, [status, me, error, signIn, signOut, leavingForExpa])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

/** `api.getMe()`, with failures turned into a message for the sign-in page. */
async function fetchMe(api: Api): Promise<{ result: Me | null; failure: string | null }> {
  try {
    return { result: await api.getMe(), failure: null }
  } catch {
    return {
      result: null,
      failure: 'We could not check your sign-in right now. Please try again in a moment.',
    }
  }
}
