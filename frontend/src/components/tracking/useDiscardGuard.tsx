/**
 * Never lose typed numbers without asking (MVP step 3, decision D7).
 *
 * `guard(action)` runs `action` straight away when nothing is unsaved; otherwise it
 * first asks "Discard unsaved changes?". Render `dialog` once, anywhere in the page.
 * Closing or reloading the tab is covered separately by a `beforeunload` warning in
 * the grid, because a browser only lets a page ask with its own built-in prompt.
 */
import { Typography } from '@mui/material'
import { useCallback, useState } from 'react'

import { ConfirmDialog } from '../ConfirmDialog'

export function useDiscardGuard(dirty: boolean) {
  // The action waiting for an answer. Stored in an object so React doesn't call it.
  const [pending, setPending] = useState<{ run: () => void } | null>(null)

  const guard = useCallback(
    (action: () => void) => {
      if (dirty) setPending({ run: action })
      else action()
    },
    [dirty],
  )

  const dialog = (
    <ConfirmDialog
      open={pending !== null}
      title="Discard unsaved changes?"
      confirmLabel="Discard changes"
      onConfirm={() => {
        const waiting = pending
        setPending(null)
        waiting?.run()
      }}
      onCancel={() => setPending(null)}
    >
      <Typography>Some numbers you typed aren't saved yet. They'll be lost.</Typography>
    </ConfirmDialog>
  )

  return { guard, dialog }
}
