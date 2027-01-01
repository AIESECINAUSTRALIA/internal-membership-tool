import { useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

import { useAuth } from './authContext'
import { peekReturnTo, takeReturnTo } from './returnTo'

/**
 * Finishes an EXPA sign-in or sign-out that started somewhere other than the main sign-in
 * page, today only the Admin console's (`/admin/sign-in`). See `auth/returnTo.ts` for why.
 *
 * - Signed in: go to the remembered path (e.g. `/admin`). The route guards there
 *   still decide what the person may see. An admin without `admin_console:view`
 *   gets the "no access" message, exactly as if they had typed the address.
 * - Sign-in failed: the backend sent the browser to `/sign-in?error=...`. If the
 *   attempt started on the admin page, show the error there instead.
 * - Signed out: EXPA sends the browser to the main site. If the person signed out of the
 *   Admin console, go back to its sign-in page (`leaveForExpaSignOut`).
 *
 * Renders nothing. Does nothing in mock mode, which never leaves the page and never
 * remembers a path.
 */
export function ResumeSignIn() {
  const { status, me } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    if (status !== 'ready') {
      return
    }

    if (me) {
      const target = takeReturnTo()
      if (target && target !== location.pathname) {
        navigate(target, { replace: true })
      }
      return
    }

    if (location.pathname !== '/sign-in') {
      return
    }
    const remembered = peekReturnTo()
    const failedSignIn = new URLSearchParams(location.search).has('error')
    const signedOutOfAdmin = remembered === '/admin/sign-in'
    if (signedOutOfAdmin || (failedSignIn && remembered?.startsWith('/admin'))) {
      takeReturnTo()
      navigate(`/admin/sign-in${location.search}`, { replace: true })
    }
  }, [status, me, location.pathname, location.search, navigate])

  return null
}
