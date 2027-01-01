/**
 * The Save row under every Tracking table: Save stays greyed out until something
 * changes, "Unsaved changes" shows while there are any, and the result of a save is
 * announced in a live region so screen readers hear it.
 */
import EditNoteOutlinedIcon from '@mui/icons-material/EditNoteOutlined'
import { Alert, Box, Button, Stack, Typography } from '@mui/material'

export interface SaveMessage {
  severity: 'success' | 'error'
  text: string
}

export function SaveBar({
  dirty,
  canSave,
  saving,
  message,
  onSave,
}: {
  dirty: boolean
  /** Something changed and nothing is invalid. */
  canSave: boolean
  saving: boolean
  message: SaveMessage | null
  onSave: () => void
}) {
  return (
    <Stack direction="row" sx={{ gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
      <Button variant="contained" onClick={onSave} disabled={saving || !canSave} sx={{ minHeight: 40 }}>
        Save
      </Button>
      {dirty && (
        <Stack direction="row" sx={{ alignItems: 'center', gap: 0.5 }}>
          <EditNoteOutlinedIcon fontSize="small" aria-hidden />
          <Typography>Unsaved changes</Typography>
        </Stack>
      )}
      <Box role="status" aria-live="polite">
        {message && !dirty && <Alert severity={message.severity}>{message.text}</Alert>}
        {message && dirty && message.severity === 'error' && <Alert severity="error">{message.text}</Alert>}
      </Box>
    </Stack>
  )
}
