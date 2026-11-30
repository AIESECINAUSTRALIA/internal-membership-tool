import { useCallback, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useAuth } from './authContext'

export const SIGN_OUT_FAILED = 'We could not sign you out. Please try again.'

/**
 * Sign out, then go to `redirectTo` (a sign-in page).
 *
 * Signing out is a request to the backend, which ends the session. If that request
 * fails, the person is still signed in. Pretending otherwise would be misleading:
 * the next page load would sign them straight back in. So on failure they stay where
 * they are and `error` holds a message to show.
 *
 * Used by the main header, the Admin console header and the not-allocated page.
 */
export function useSignOut(redirectTo: string) {
  const { signOut } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)

  const handleSignOut = useCallback(async () => {
    setError(null)
    try {
      await signOut()
    } catch {
      setError(SIGN_OUT_FAILED)
      return
    }
    navigate(redirectTo, { replace: true })
  }, [signOut, navigate, redirectTo])

  const clearError = useCallback(() => setError(null), [])

  return { signOut: handleSignOut, error, clearError }
}
