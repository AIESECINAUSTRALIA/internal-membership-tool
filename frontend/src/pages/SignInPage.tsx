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
 * Sign in (spec §2A.3). With real sign-in (VITE_AUTH_MODE=expa, docs/auth.md) this
 * is a single "Sign in with EXPA" button. In mock mode it is the development
 * placeholder: one plain button that signs in as a mock persona. In the local dev
 * sign-in (VITE_AUTH_MODE=dev) it lists the seeded people to sign in as.
 * There is no other way in.
 */
export function SignInPage() {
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
      // Mock and dev: the guard on this route then sends the person onward.
      // EXPA: the browser leaves for EXPA and returns to the app, signed in.
      await signIn({ asEmail })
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
    <AuthLayout footer={expa ? undefined : <SignInFooter dev={dev} />}>
      <Typography variant="displaySm" component="h1">
        Sign in
      </Typography>
      <Typography sx={{ mt: 1.5, mb: 4 }}>
        {dev ? 'Choose a seeded person to sign in as.' : 'Use your AIESEC EXPA account.'}
      </Typography>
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
      <Typography color="text.secondary" sx={{ mt: 3, textWrap: 'balance' }}>
        New here? Someone in your EB or MC needs to add you first.
      </Typography>
    </AuthLayout>
  )
}

/** The note under the form. Real EXPA sign-in has none. */
function SignInFooter({ dev }: { dev: boolean }) {
  return (
    <Typography variant="caption">
      {dev
        ? 'Local dev sign-in. Never available on a deployed site.'
        : 'Development sign-in. Real sign-in uses a single “Sign in with EXPA” button.'}
    </Typography>
  )
}
