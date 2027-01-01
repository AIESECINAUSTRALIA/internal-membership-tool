import { Alert, Link, Typography } from '@mui/material'
import { useState } from 'react'

import { useApi } from '../api/ApiContext'
import { useAuth } from './authContext'

export const EXPA_STILL_SIGNED_IN =
  'You may still be signed in to EXPA, because your browser blocked the window that signs you out. On a shared computer, use the link above.'

/**
 * "Use a different account", under the sign-in button (docs/auth.md, "Signing out").
 *
 * For when the browser is still signed in to EXPA as someone else: "Sign in with EXPA"
 * would let that person straight in. "Sign out" normally takes care of it, but not if the
 * browser blocked its window, or if they signed in to EXPA on another site. EXPA can't send
 * people back here afterwards, so it opens in a new tab and this page says what to do.
 *
 * Shows nothing with mock or local dev sign-in, which don't use EXPA accounts.
 */
export function UseDifferentAccount() {
  const { expaSignOutUrl } = useApi()
  const [opened, setOpened] = useState(false)
  const { expaStillSignedIn } = useAuth()

  if (!expaSignOutUrl) {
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
