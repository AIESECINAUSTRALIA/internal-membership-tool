import { Alert, Button, Stack, Typography } from '@mui/material'
import { useEffect, useState } from 'react'

import { useApi } from '../api/ApiContext'
import type { DevPersona } from '../api/types'

/**
 * Local dev sign-in (VITE_AUTH_MODE=dev, docs/auth.md): one button per seeded person
 * (GET /api/v1/auth/dev-personas). Used by the main and Admin console sign-in pages.
 */
export function DevPersonaList({ busy, onPick }: { busy: boolean; onPick: (email: string) => void }) {
  const { listDevPersonas } = useApi()
  const [people, setPeople] = useState<DevPersona[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)

  useEffect(() => {
    let mounted = true
    listDevPersonas?.()
      .then((result) => mounted && setPeople(result))
      .catch(() => mounted && setLoadFailed(true))
    return () => {
      mounted = false
    }
  }, [listDevPersonas])

  if (loadFailed) {
    return (
      <Alert severity="error">
        Could not load the people to sign in as. Is the backend running with
        DEV_LOGIN_ENABLED=true?
      </Alert>
    )
  }

  if (people === null) {
    return <Typography color="text.secondary">Loading people…</Typography>
  }

  if (people.length === 0) {
    return (
      <Alert severity="info">
        No one can sign in yet: the database has no people with an active membership.
        Load the demo people with <code>make seed-demo</code>.
      </Alert>
    )
  }

  return (
    <Stack spacing={1.5}>
      {people.map((person) => (
        <Button
          key={person.email}
          variant="outlined"
          size="large"
          fullWidth
          disabled={busy}
          onClick={() => onPick(person.email)}
          sx={{ flexDirection: 'column', alignItems: 'flex-start', textAlign: 'left' }}
        >
          <span>{person.fullName}</span>
          {person.memberships.map((label) => (
            <Typography key={label} variant="body2" component="span">
              {label}
            </Typography>
          ))}
        </Button>
      ))}
    </Stack>
  )
}
