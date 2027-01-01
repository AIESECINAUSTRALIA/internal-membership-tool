/**
 * One number in the scorecard grid, the team table or the goal editor.
 *
 * Why a text box and not `type="number"`: number inputs silently accept "1e3", change
 * the value when you scroll over them, and their steppers are tiny on a phone. A text
 * box with `inputmode="numeric"` still opens the number keypad on mobile (GOV.UK
 * Design System advice), and `parseCellInput` (lib/cellInput.ts) decides what counts
 * as a number.
 *
 * A cell that can't be changed is `ReadOnlyCell`: plain grey text, not a box, so it's
 * obvious at a glance that it can't be typed into.
 */
import { Box, TextField, Typography } from '@mui/material'
import { useId, type Ref } from 'react'

import { handleCellKey } from '../../lib/cellNavigation'
import { EMPTY_MARK } from '../../lib/tracking'
import { visuallyHidden } from '../../lib/visuallyHidden'

export function NumberCell({
  value,
  onChange,
  label,
  error = null,
  note,
  row,
  col,
  inputRef,
  placeholder = EMPTY_MARK,
}: {
  /** The text in the box, exactly as typed. */
  value: string
  onChange: (text: string) => void
  /** Read by screen readers, e.g. "Initial contacts, week 14–20 Dec 2026". */
  label: string
  error?: string | null
  /** A short extra fact read after the label, e.g. "Entered by your team leader". */
  note?: string
  /** Position in the table, for the arrow keys (lib/cellNavigation.ts). */
  row: number
  col: number
  inputRef?: Ref<HTMLInputElement>
  placeholder?: string
}) {
  const noteId = useId()
  const errorId = useId()
  const describedBy = [note ? noteId : null, error ? errorId : null].filter(Boolean).join(' ') || undefined

  return (
    <>
      <TextField
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={handleCellKey}
        size="small"
        type="text"
        error={!!error}
        helperText={error ?? undefined}
        inputRef={inputRef}
        placeholder={placeholder}
        slotProps={{
          // Empty boxes get a lighter edge (theme.ts, MuiOutlinedInput).
          input: { className: value === '' ? 'cell-empty' : undefined },
          htmlInput: {
            inputMode: 'numeric',
            'aria-label': label,
            'aria-invalid': !!error,
            'aria-describedby': describedBy,
            'data-row': row,
            'data-col': col,
            style: { textAlign: 'center', paddingTop: 6, paddingBottom: 6 },
          },
          formHelperText: { id: errorId, sx: { mx: 0, maxWidth: '12ch', whiteSpace: 'normal' } },
        }}
        sx={{ width: '8ch', minWidth: 64 }}
      />
      {note && (
        <span id={noteId} hidden>
          {note}
        </span>
      )}
    </>
  )
}

/** A number that can't be changed here: grey text, or a dash when nothing was reported. */
export function ReadOnlyCell({ value, label, reason }: { value: number | undefined; label: string; reason: string }) {
  return (
    <Box component="span" sx={{ display: 'inline-block', minWidth: 64, textAlign: 'center' }}>
      <Typography component="span" color="text.secondary" aria-hidden>
        {value === undefined ? EMPTY_MARK : value}
      </Typography>
      <Box component="span" sx={visuallyHidden}>
        {label}: {value === undefined ? 'not reported' : value}. {reason}
      </Box>
    </Box>
  )
}
