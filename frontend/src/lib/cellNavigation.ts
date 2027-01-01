/**
 * Spreadsheet-style keys in the Tracking tables: arrow keys and Enter move between
 * number boxes. Tab already works, because the boxes are in reading order.
 *
 * Each box carries `data-row` and `data-col`; the table carries `data-cell-grid`.
 * Left and Right only move once the text cursor is at the start or end of the box,
 * so they still move the cursor inside a number. Read-only cells have no box, so
 * the search carries on past them to the next box in that direction.
 */
import type { KeyboardEvent } from 'react'

const STEPS: Record<string, [number, number]> = {
  ArrowUp: [-1, 0],
  ArrowDown: [1, 0],
  ArrowLeft: [0, -1],
  ArrowRight: [0, 1],
  Enter: [1, 0],
}

/** How far to look for the next box before giving up (more than any table's size). */
const MAX_SKIP = 60

export function handleCellKey(event: KeyboardEvent<HTMLElement>): void {
  const input = event.target as HTMLInputElement
  const grid = input.closest('[data-cell-grid]')
  if (!grid || input.dataset.row === undefined || input.dataset.col === undefined) return

  let step = STEPS[event.key]
  if (!step) return
  if (event.key === 'Enter' && event.shiftKey) step = [-1, 0]
  const atStart = input.selectionStart === 0 && input.selectionEnd === 0
  const atEnd = input.selectionStart === input.value.length
  if (event.key === 'ArrowLeft' && !atStart) return
  if (event.key === 'ArrowRight' && !atEnd) return

  let row = Number(input.dataset.row)
  let col = Number(input.dataset.col)
  for (let i = 0; i < MAX_SKIP; i++) {
    row += step[0]
    col += step[1]
    const next = grid.querySelector<HTMLInputElement>(`input[data-row="${row}"][data-col="${col}"]`)
    if (next) {
      event.preventDefault()
      next.focus()
      next.select()
      return
    }
  }
}
