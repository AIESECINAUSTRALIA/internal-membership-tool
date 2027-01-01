import { Alert, Link, Typography } from '@mui/material'
import { useState } from 'react'

import { useApi } from '../api/ApiContext'
import { useAuth } from './authContext'

export const EXPA_STILL_SIGNED_IN =
  'You may still be signed in to EXPA, because your browser blocked the window that signs you out. On a shared computer, use the link above.'

/**
 * "Use a different account", under the sign-in button (docs/auth.md, "Signing out").
 *
 * "Sign out" normally signs people out of EXPA too, so this only shows when that can't have
 * happened, and "Sign in with EXPA" would pick the same account again:
 *
 * - the browser blocked the sign-out window, or
 * - EXPA signed them in but we refused the account (`signInFailed`), so they never got in
 *   and have no "Sign out" button.
 *
 * It opens in a new tab, because we can't rely on EXPA to send people back here.
 *
 * Shows nothing with mock or local dev sign-in, which don't use EXPA accounts.
 */
export function UseDifferentAccount({ signInFailed }: { signInFailed: boolean }) {
  const { expaSignOutUrl } = useApi()
  const [opened, setOpened] = useState(false)
  const { expaStillSignedIn } = useAuth()

  const needed = signInFailed || expaStillSignedIn
  if (!expaSignOutUrl || !needed) {
    return null
  }

  return (
    <>
      <Typography sx={{ mt: 2 }}>
        <Link href={expaSignOutUrl} target="_blank" rel="noopener" onClick={() => setOpened(true)}>
          Use a different account (opens EXPA in a new tab)
        </Link>
      </Typography>
      {!opened && expaStillSignedIn && (
        <Alert severity="warning" sx={{ mt: 2 }}>
          {EXPA_STILL_SIGNED_IN}
        </Alert>
      )}
      {opened && (
        <Alert severity="info" sx={{ mt: 2 }}>
          The new tab signs you out of EXPA. Close that tab, then choose &ldquo;Sign in with
          EXPA&rdquo; here. If it shows an error, you were already signed out.
        </Alert>
      )}
    </>
  )
}
