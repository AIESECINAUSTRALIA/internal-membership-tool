import { Alert, Link, Typography } from '@mui/material'
import { useState } from 'react'

import { useApi } from '../api/ApiContext'

/**
 * "Use a different account", under the sign-in button (docs/auth.md, "Switching accounts").
 *
 * Signing out of this app leaves the browser signed in to EXPA, so "Sign in with EXPA"
 * lets the same person straight back in. This link signs them out of EXPA too. EXPA can't
 * send people back here afterwards, so it opens in a new tab and this page says what to do.
 *
 * Shows nothing with mock or local dev sign-in, which don't use EXPA accounts.
 */
export function UseDifferentAccount() {
  const { expaSignOutUrl } = useApi()
  const [opened, setOpened] = useState(false)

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
      {opened && (
        <Alert severity="info" sx={{ mt: 2 }}>
          The new tab signs you out of EXPA. Close that tab, then choose &ldquo;Sign in with
          EXPA&rdquo; here. If it shows an error, you were already signed out.
        </Alert>
      )}
    </>
  )
}
