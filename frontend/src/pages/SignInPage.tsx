import { Alert, Button, Typography } from '@mui/material'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { useApi } from '../api/ApiContext'
import { useAuth } from '../auth/authContext'
import { SIGN_IN_START_FAILED, signInErrorMessage } from '../auth/signInErrors'
import { AuthLayout } from '../layout/AuthLayout'

/**
 * Sign in (spec §2A.3). With real sign-in (VITE_AUTH_MODE=expa, docs/auth.md) this
 * is a single "Sign in with EXPA" button. In mock mode it is the development
 * placeholder: one plain button that signs in as a mock persona. There is no other way in.
 */
export function SignInPage() {
  const { signIn, error } = useAuth()
  const { signInMethod } = useApi()
  const expa = signInMethod === 'expa'
  const [busy, setBusy] = useState(false)
  const [startError, setStartError] = useState<string | null>(null)
  const [searchParams] = useSearchParams()
  const callbackError = signInErrorMessage(searchParams.get('error'))

  const handleSignIn = async () => {
    setBusy(true)
    setStartError(null)
    try {
      // Mock: the guard on this route then sends the person onward.
      // EXPA: the browser leaves for EXPA and returns to the app, signed in.
      await signIn()
    } catch {
      setStartError(SIGN_IN_START_FAILED)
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
        Sign in
      </Typography>
      <Typography sx={{ mt: 1.5, mb: 4 }}>Use your AIESEC EXPA account.</Typography>
      {message && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {message}
        </Alert>
      )}
      <Button variant="contained" size="large" fullWidth onClick={handleSignIn} disabled={busy}>
        {expa ? 'Sign in with EXPA' : 'Sign in'}
      </Button>
      <Typography color="text.secondary" sx={{ mt: 3, textWrap: 'balance' }}>
        New here? Someone in your EB or MC needs to add you first.
      </Typography>
    </AuthLayout>
  )
}
