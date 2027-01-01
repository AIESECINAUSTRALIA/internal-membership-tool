/**
 * A metric's name in the first column of a Tracking table. Long names wrap instead of
 * pushing the number boxes out of view, and the description is in a tooltip on an
 * info button you can reach with the keyboard.
 */
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined'
import { IconButton, Stack, Tooltip, Typography } from '@mui/material'
import type { ReactNode } from 'react'

export function MetricName({ label, description, children }: { label: string; description?: string | null; children?: ReactNode }) {
  return (
    <Stack spacing={0.25}>
      <Stack direction="row" sx={{ alignItems: 'center', gap: 0.25 }}>
        <Typography component="span" sx={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
          {label}
        </Typography>
        {description && (
          <Tooltip title={description}>
            <IconButton size="small" aria-label={`About ${label}`} sx={{ p: 0.25 }}>
              <InfoOutlinedIcon fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
      </Stack>
      {children}
    </Stack>
  )
}
