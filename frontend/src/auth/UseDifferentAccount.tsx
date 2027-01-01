import { Link, Typography } from '@mui/material'
import { useLocation } from 'react-router-dom'

import { useApi } from '../api/ApiContext'
import { leaveForExpaSignOut } from './leaveForExpaSignOut'

/**
 * "Use a different account", under the sign-in button (docs/auth.md, "Signing out").
 *
 * Only shows after a failed sign-in. EXPA may have signed the person in with an account we
 * refused. They never got in, so they have no "Sign out" button, and "Sign in with EXPA"
 * would pick the same account again. This signs them out of EXPA and brings them back.
 *
 * Shows nothing with mock or local dev sign-in, which don't use EXPA accounts.
 */
export function UseDifferentAccount({ signInFailed }: { signInFailed: boolean }) {
  const api = useApi()
  const { pathname } = useLocation()

  if (!api.signOutOfExpa || !signInFailed) {
    return null
  }

  return (
    <Typography sx={{ mt: 2 }}>
      <Link component="button" variant="inherit" onClick={() => leaveForExpaSignOut(api, pathname)}>
        Use a different account
      </Link>
    </Typography>
  )
}
