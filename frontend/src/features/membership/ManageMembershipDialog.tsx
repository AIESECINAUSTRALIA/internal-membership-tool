import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { DatePicker } from '@mui/x-date-pickers/DatePicker'
import dayjs, { type Dayjs } from 'dayjs'
import { useEffect, useState } from 'react'

import { useApi } from '../../api/ApiContext'
import type { CorrectDetailsInput, KeyLabel, MemberSummaryRow, MembershipDetail } from '../../api/types'
import { ConfirmDialog } from '../../components/ConfirmDialog'
import { formatDate, fullName, roleLabel } from '../../lib/labels'

export type ManageKind = 'extend' | 'move' | 'details'

interface Props {
  kind: ManageKind
  row: MemberSummaryRow
  /** Memberships of this person the action may be applied to (from `rowActions`). */
  eligibleRoleIds: string[]
  onClose: () => void
  /** Called after the change is saved, with the message to show. */
  onDone: (message: string) => void
}

/** Shown in place of "Loading…" when the membership's details could not be fetched. */
const LOAD_ERROR = 'Could not load this membership. Close and try again.'

const TEXT = {
  extend: { title: 'Extend term', done: 'Term extended', confirm: 'Extend term' },
  move: { title: 'Move to team', done: 'Moved to team', confirm: 'Move to team' },
  details: { title: 'Edit details', done: 'Details saved', confirm: 'Save details' },
} as const

/** "Edit details" fixes mistakes; a real change of role is a new membership (§5.1). */
const DETAILS_INFO = 'Use this to fix a mistake. For a real change of role, end this membership and add a new one.'

/** What "Edit details" changed. A field left undefined keeps the loaded value. */
interface DetailEdits {
  positionKey?: string
  functionKey?: string
  start?: Dayjs | null
  end?: Dayjs | null
}

const iso = (value: Dayjs | null | undefined) => (value && value.isValid() ? value.format('YYYY-MM-DD') : null)

/**
 * Extend term, Move to team and Edit details (spec §2A.5). Both work on ONE membership, because the
 * hierarchy rule compares the specific membership acted on (§3.4). The person may hold
 * several, so a picker appears when more than one is eligible. Both ask for a second
 * confirmation before anything changes.
 */
export function ManageMembershipDialog({ kind, row, eligibleRoleIds, onClose, onDone }: Props) {
  const api = useApi()
  const [roleId, setRoleId] = useState(eligibleRoleIds[0])
  const [loaded, setLoaded] = useState<MembershipDetail | null>(null)
  const [newEnd, setNewEnd] = useState<Dayjs | null>(null)
  const [teamId, setTeamId] = useState('')
  const [edits, setEdits] = useState<DetailEdits>({})
  const [submitted, setSubmitted] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [serverError, setServerError] = useState<string | null>(null)
  // Which membership failed to load, so picking another one clears the error.
  const [failedRoleId, setFailedRoleId] = useState<string | null>(null)
  const loadError = failedRoleId === roleId ? LOAD_ERROR : null

  useEffect(() => {
    let cancelled = false
    api.getMembershipDetail(roleId).then(
      (detail) => {
        if (!cancelled) setLoaded(detail)
      },
      () => {
        if (!cancelled) setFailedRoleId(roleId)
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, roleId])

  const detail = loaded?.membershipId === roleId ? loaded : null
  const personName = fullName(row.firstName, row.lastName)
  const role = row.roles.find((r) => r.membershipId === roleId)
  const roleText = role ? roleLabel(role.position, role.function) : ''
  const currentEnd = detail?.endDate ? dayjs(detail.endDate) : null
  const chosenTeam = detail?.teamOptions.find((t) => t.id === teamId)

  const endError = !newEnd?.isValid()
    ? 'Enter a new end date.'
    : currentEnd && !newEnd.isAfter(currentEnd, 'day')
      ? 'Choose a date after the current end date.'
      : ''
  const teamError = !chosenTeam ? 'Choose a team.' : ''

  // Edit details: each field shows the edit if there is one, else the loaded value.
  const positionKey = edits.positionKey ?? detail?.position.key ?? ''
  const functionKey = edits.functionKey ?? detail?.function?.key ?? ''
  const start = edits.start !== undefined ? edits.start : detail ? dayjs(detail.startDate) : null
  const end = edits.end !== undefined ? edits.end : currentEnd
  const detailsChanges: CorrectDetailsInput = {}
  if (detail) {
    if (positionKey !== detail.position.key) detailsChanges.positionKey = positionKey
    if (functionKey && functionKey !== (detail.function?.key ?? '')) detailsChanges.functionKey = functionKey
    if (iso(start) && iso(start) !== detail.startDate) detailsChanges.startDate = iso(start)!
    if (iso(end) && iso(end) !== detail.endDate) detailsChanges.endDate = iso(end)!
  }
  const detailsError = !iso(start)
    ? 'Enter a start date.'
    : !iso(end)
      ? 'Enter an end date.'
      : end!.isBefore(start!, 'day')
        ? 'The end date must be on or after the start date.'
        : ''
  const positionLabel = detail?.editOptions.positions.find((p) => p.key === positionKey)?.label ?? detail?.position.label
  const functionLabel = detail?.editOptions.functions.find((f) => f.key === functionKey)?.label ?? detail?.function?.label
  // The current position or function may not be offered (e.g. it's no longer in use),
  // so it's added to the list to keep the select showing what's there now.
  const positionChoices = detail
    ? withCurrent(detail.editOptions.positions, { key: detail.position.key, label: detail.position.label })
    : []
  const functionChoices = detail ? withCurrent(detail.editOptions.functions, detail.function) : []

  const error = kind === 'extend' ? endError : kind === 'move' ? teamError : detailsError

  const review = () => {
    setSubmitted(true)
    if (!error && detail) setConfirming(true)
  }

  const apply = async () => {
    setBusy(true)
    setServerError(null)
    try {
      const result =
        kind === 'extend'
          ? await api.extendTerm(roleId, newEnd!.format('YYYY-MM-DD'))
          : kind === 'move'
            ? await api.moveToTeam(roleId, teamId)
            : await api.correctMemberDetails(roleId, detailsChanges)
      if (result.status === 'ok') onDone(TEXT[kind].done)
      else setServerError(result.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <Dialog open={!confirming} onClose={onClose} maxWidth="sm" fullWidth>
        <DialogTitle>{TEXT[kind].title}</DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Typography>{personName}</Typography>
            {loadError && <Alert severity="error">{loadError}</Alert>}
            {eligibleRoleIds.length > 1 && (
              <TextField select label="Membership" value={roleId} onChange={(e) => { setRoleId(e.target.value); setTeamId(''); setNewEnd(null); setEdits({}); setSubmitted(false) }} fullWidth>
                {eligibleRoleIds.map((id) => {
                  const r = row.roles.find((x) => x.membershipId === id)
                  return <MenuItem key={id} value={id}>{r ? roleLabel(r.position, r.function) : id}</MenuItem>
                })}
              </TextField>
            )}
            {kind === 'extend' && (
              <>
                <Typography color="text.secondary">
                  {detail ? `${roleText} ends on ${formatDate(detail.endDate)}.` : loadError ? null : 'Loading…'}
                </Typography>
                <DatePicker
                  label="New end date"
                  format="DD/MM/YYYY"
                  value={newEnd}
                  onChange={setNewEnd}
                  minDate={currentEnd?.add(1, 'day')}
                  slotProps={{ textField: { required: true, fullWidth: true, error: submitted && !!endError, helperText: submitted ? endError : undefined } }}
                />
              </>
            )}
            {kind === 'move' && (
              <>
                <Typography color="text.secondary">
                  {detail ? `Current team: ${detail.currentTeam?.name ?? 'No team'}.` : loadError ? null : 'Loading…'}
                </Typography>
                {detail && detail.teamOptions.length === 0 ? (
                  <Alert severity="info">There are no other teams in this LC and function to move them to.</Alert>
                ) : (
                  <TextField select label="Move to" required value={teamId} onChange={(e) => setTeamId(e.target.value)} error={submitted && !!teamError} helperText={submitted ? teamError : undefined} disabled={!detail} fullWidth>
                    {(detail?.teamOptions ?? []).map((t) => (
                      <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>
                    ))}
                  </TextField>
                )}
              </>
            )}
            {kind === 'details' && (
              <>
                <Alert severity="info">{DETAILS_INFO}</Alert>
                {!detail && !loadError && <Typography color="text.secondary">Loading…</Typography>}
                {detail && (
                  <>
                    <TextField select label="Position" value={positionKey} onChange={(e) => setEdits({ ...edits, positionKey: e.target.value })} fullWidth>
                      {positionChoices.map((p) => (
                        <MenuItem key={p.key} value={p.key}>{p.label}</MenuItem>
                      ))}
                    </TextField>
                    <TextField select label="Function" value={functionKey} onChange={(e) => setEdits({ ...edits, functionKey: e.target.value })} fullWidth>
                      {functionChoices.map((f) => (
                        <MenuItem key={f.key} value={f.key}>{f.label}</MenuItem>
                      ))}
                    </TextField>
                    <DatePicker
                      label="Start date"
                      format="DD/MM/YYYY"
                      value={start}
                      onChange={(value) => setEdits({ ...edits, start: value })}
                      maxDate={dayjs()}
                      slotProps={{ textField: { required: true, fullWidth: true } }}
                    />
                    <DatePicker
                      label="End date"
                      format="DD/MM/YYYY"
                      value={end}
                      onChange={(value) => setEdits({ ...edits, end: value })}
                      minDate={dayjs()}
                      slotProps={{ textField: { required: true, fullWidth: true, error: submitted && !!detailsError, helperText: submitted ? detailsError : undefined } }}
                    />
                  </>
                )}
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="contained" onClick={review} disabled={!detail || (kind === 'move' && detail.teamOptions.length === 0)}>
            {TEXT[kind].title}
          </Button>
        </DialogActions>
      </Dialog>

      <ConfirmDialog
        open={confirming}
        title={`${TEXT[kind].title}?`}
        confirmLabel={TEXT[kind].confirm}
        busy={busy}
        error={serverError}
        onConfirm={() => void apply()}
        onCancel={() => { setConfirming(false); setServerError(null) }}
      >
        {kind === 'details' ? (
          <Typography>
            {Object.keys(detailsChanges).length === 0
              ? `Nothing has changed for ${personName}'s ${roleText}.`
              : `${personName} will be ${positionLabel ?? ''}${functionLabel ? ` (${functionLabel})` : ''} from ${formatDate(iso(start))} to ${formatDate(iso(end))}.`}
          </Typography>
        ) : (
          <Typography>
            {kind === 'extend' && detail && newEnd
              ? `${personName}'s ${roleText} term will now end on ${formatDate(newEnd.format('YYYY-MM-DD'))} instead of ${formatDate(detail.endDate)}.`
              : `${personName} will move from ${detail?.currentTeam?.name ?? 'no team'} to ${chosenTeam?.name ?? ''}.`}
          </Typography>
        )}
      </ConfirmDialog>
    </>
  )
}

/** `options`, plus `current` at the front if it isn't one of them. */
function withCurrent(options: KeyLabel[], current: KeyLabel | null): KeyLabel[] {
  if (!current || options.some((o) => o.key === current.key)) return options
  return [current, ...options]
}
