import { alpha, type Theme } from '@mui/material/styles'

/** Shared table styles for the Tracking tables (MUI `sx` objects, theme tokens only). */

/** Styles for the sticky first column: stays in view while the rest scrolls sideways,
 * and wraps long names so it never grows wider than this. */
export const firstColumn = {
  position: 'sticky',
  left: 0,
  // Above the scrolling cells, below the sticky header row (2) and its corner (3).
  zIndex: 1,
  bgcolor: 'background.paper',
  width: 200,
  minWidth: 140,
  maxWidth: 220,
  whiteSpace: 'normal',
  borderRight: 1,
  borderRightColor: 'divider',
} as const

/** The top-left cell: sticky both ways, so it sits above the header and the column. */
export const cornerCell = { ...firstColumn, zIndex: 3 } as const

/**
 * The current week's column, shaded top to bottom. The shade is a see-through gray, so
 * it's laid over solid white: a sticky header cell must not let rows show through.
 */
export const currentColumn = {
  bgcolor: 'background.paper',
  backgroundImage: (theme: Theme) =>
    `linear-gradient(${theme.palette.action.hover}, ${theme.palette.action.hover})`,
} as const

/** A number that meets its weekly goal: a faint green tint (a tick says it too). */
export const goalMetColumn = {
  backgroundImage: (theme: Theme) =>
    `linear-gradient(${alpha(theme.palette.success.main, 0.12)}, ${alpha(theme.palette.success.main, 0.12)})`,
} as const

/** The box a table scrolls in: both ways, so the header row can stay in view. */
export const scrollRegion = { overflow: 'auto', maxWidth: '100%', maxHeight: '70vh' } as const

/** An icon pinned to the left or right edge of a cell, so the box stays centred. */
export const cellIcon = (side: 'left' | 'right') =>
  ({
    position: 'absolute',
    top: '50%',
    transform: 'translateY(-50%)',
    [side]: 4,
    display: 'flex',
  }) as const

/** Compact rows: less padding than MUI's small table. */
export const compactCells = {
  '& td, & th': { py: 0.5, px: 1 },
} as const
