import { Alert, Button, Typography } from '@mui/material'

import { useSignOut } from '../auth/useSignOut'
import { AuthLayout } from '../layout/AuthLayout'

/**
 * Shown to someone who signed in but has no active membership: not added yet, or their
 * term has ended (spec §2A.3, §9). The message is fixed wording from the spec.
 */
export function NotAllocatedPage() {
  const signOut = useSignOut('/sign-in')

  return (
    <AuthLayout>
      <Typography variant="displaySm" component="h1" sx={{ mb: 4, textWrap: 'balance' }}>
        You have not been allocated yet, please contact someone in your EB or MC
      </Typography>
      {signOut.error && (
        <Alert severity="error" sx={{ mb: 3 }}>
          {signOut.error}
        </Alert>
      )}
      <Button variant="outlined" color="primary" size="large" onClick={signOut.signOut}>
        Sign out
      </Button>
    </AuthLayout>
  )
}
