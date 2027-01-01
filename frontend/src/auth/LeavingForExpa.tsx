import { Typography } from '@mui/material'
import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'

import { useApi } from '../api/ApiContext'
import { leaveForExpaSignOut } from './leaveForExpaSignOut'

/**
 * Takes the sign-in button's place for the moment after "Sign out", while the browser goes
 * to EXPA to sign out there too (docs/auth.md, "Signing out").
 *
 * The button has to be gone: pressing it before EXPA has signed the person out would let
 * them straight back in without a password.
 *
 * Leaving starts here, on the sign-in page, rather than in `signOut`. That way the Back
 * button returns to the sign-in page if EXPA shows an error.
 */
export function LeavingForExpa() {
  const api = useApi()
  const { pathname } = useLocation()

  useEffect(() => {
    leaveForExpaSignOut(api, pathname)
  }, [api, pathname])

  return <Typography role="status">Signing you out…</Typography>
}
