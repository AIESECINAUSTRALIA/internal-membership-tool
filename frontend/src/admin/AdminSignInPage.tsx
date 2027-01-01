import { Alert, Button, Typography } from '@mui/material'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { useApi } from '../api/ApiContext'
import { useAuth } from '../auth/authContext'
import { DevPersonaList } from '../auth/DevPersonaList'
import { LeavingForExpa } from '../auth/LeavingForExpa'
import { SIGN_IN_START_FAILED, signInErrorMessage } from '../auth/signInErrors'
import { UseDifferentAccount } from '../auth/UseDifferentAccount'
import { AuthLayout } from '../layout/AuthLayout'

/**
 * The Admin console's own sign-in page (spec §2A.2): a separate address
 * (`/admin/sign-in`) from the main app's `/sign-in`, so a normal user never lands here
 * by following a link.
 *
 * Same sign-in as the main app: with real sign-in (VITE_AUTH_MODE=expa, docs/auth.md)
 * a single "Sign in with EXPA" button; in mock mode the development placeholder.
 * Signing in proves who the person is. Whether they may use the console is then
 * decided by the `admin_console:view` permission (`RequireAdminConsole`), which the
 * backend resolves from their positions.
 *
 * EXPA always returns the browser to `/`, so the button asks to come back to `/admin`
 * (`auth/returnTo.ts`). A failed EXPA sign-in is shown here too: `ResumeSignIn`
 * forwards the `?error=` from `/sign-in`.
 */
export function AdminSignInPage() {
  const { signIn, error, leavingForExpa } = useAuth()
  const { signInMethod } = useApi()
  const expa = signInMethod === 'expa'
  const dev = signInMethod === 'dev'
  const [busy, setBusy] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [searchParams] = useSearchParams()
  const callbackError = signInErrorMessage(searchParams.get('error'))

  const handleSignIn = async (asEmail?: string) => {
    setBusy(true)
    setStartError(null)
    try {
      // Mock: the guard on this route then sends the person onward.
      // EXPA: the browser leaves for EXPA and comes back to /admin, signed in.
      await signIn({ returnTo: '/admin', asEmail })
    } catch (failure) {
      // The dev sign-in refuses with the same reason as the EXPA callback.
      const refused = failure instanceof Error && failure.message === 'not_allocated'
      setStartError(refused ? signInErrorMessage('not_allocated') : SIGN_IN_START_FAILED)
    } finally {
      setBusy(false)
    }
  }

  const message = startError ?? error ?? callbackError

  return (
    <AuthLayout
      footer={
        expa ? undefined : (
          <Typography variant="caption">
            Development sign-in. Real sign-in uses a single &ldquo;Sign in with EXPA&rdquo; button.
          </Typography>
        )
      }
    >
      <Typography variant="displaySm" component="h1">
        Admin console
      </Typography>
      <Typography sx={{ mt: 1.5, mb: 4 }}>Use your AIESEC EXPA account. Access is restricted.</Typography>
      {message && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {message}
        </Alert>
      )}
      {leavingForExpa ? (
        <LeavingForExpa />
      ) : dev ? (
        <DevPersonaList busy={busy} onPick={(email) => handleSignIn(email)} />
      ) : (
        <Button
          variant="contained"
          size="large"
          fullWidth
          onClick={() => handleSignIn()}
          disabled={busy}
        >
          {expa ? 'Sign in with EXPA' : 'Sign in'}
        </Button>
      )}
      {!leavingForExpa && <UseDifferentAccount signInFailed={callbackError !== null} />}
    </AuthLayout>
  )
}
