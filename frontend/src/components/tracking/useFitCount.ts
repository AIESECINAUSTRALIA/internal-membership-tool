/**
 * How many week columns fit in the space the grid has, so the last column is never
 * cut off: one on a phone (Tech Lead, 2026-12-29), up to `max` on wider screens.
 * Before the width is known (and in tests, where nothing has a size) it's `max`.
 */
import { useMediaQuery, useTheme } from '@mui/material'
import { useEffect, useState, type RefObject } from 'react'

export function useFitCount(
  ref: RefObject<HTMLElement | null>,
  { columnWidth, reserved, max }: { columnWidth: number; reserved: number; max: number },
): number {
  const theme = useTheme()
  const phone = useMediaQuery(theme.breakpoints.down('sm'))
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const element = ref.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element)
    return () => observer.disconnect()
  }, [ref])

  if (phone) return 1
  if (width === 0) return max
  return Math.max(1, Math.min(max, Math.floor((width - reserved) / columnWidth)))
}
