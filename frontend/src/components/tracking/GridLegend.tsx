/** What the marks in the Tracking tables mean, so nobody has to guess. */
import LockOutlinedIcon from '@mui/icons-material/LockOutlined'
import SupervisorAccountOutlinedIcon from '@mui/icons-material/SupervisorAccountOutlined'
import { Box, Stack, Typography } from '@mui/material'
import type { ReactNode } from 'react'

import { EMPTY_MARK } from '../../lib/tracking'

export function GridLegend({ emptyMeans = 'not reported', showLeader = true }: { emptyMeans?: string; showLeader?: boolean }) {
  const items: { mark: ReactNode; text: string }[] = [
    { mark: <Typography component="span">{EMPTY_MARK}</Typography>, text: emptyMeans },
    ...(showLeader
      ? [{ mark: <SupervisorAccountOutlinedIcon fontSize="small" />, text: 'Entered by your team leader' }]
      : []),
    { mark: <LockOutlinedIcon fontSize="small" />, text: "Locked: can't be changed here" },
  ]
  return (
    <Stack
      component="ul"
      aria-label="What the symbols mean"
      direction="row"
      sx={{ listStyle: 'none', p: 0, m: 0, gap: 2, flexWrap: 'wrap', color: 'text.secondary' }}
    >
      {items.map((item) => (
        <Stack key={item.text} component="li" direction="row" sx={{ alignItems: 'center', gap: 0.75 }}>
          <Box component="span" aria-hidden sx={{ display: 'inline-flex' }}>
            {item.mark}
          </Box>
          <Typography variant="body2">{item.text}</Typography>
        </Stack>
      ))}
    </Stack>
  )
}
