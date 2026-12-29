/** Where the view sits (Australia › MU › oGV › Team A): click a level to move back up. */
import { Breadcrumbs, Link, Typography } from '@mui/material'

import type { GvaTarget } from '../../api/types'

export function DataBreadcrumb({ path, onOpen }: { path: GvaTarget[]; onOpen: (target: GvaTarget) => void }) {
  return (
    <Breadcrumbs aria-label="View">
      {path.map((target, i) =>
        i === path.length - 1 ? (
          <Typography key={i} color="text.primary" aria-current="page" sx={{ fontWeight: 700 }}>
            {target.label}
          </Typography>
        ) : (
          <Link key={i} component="button" underline="always" color="text.primary" onClick={() => onOpen(target)}>
            {target.label}
          </Link>
        ),
      )}
    </Breadcrumbs>
  )
}
