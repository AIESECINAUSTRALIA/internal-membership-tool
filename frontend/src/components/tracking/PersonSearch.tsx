/**
 * Find a person below you, for Track someone and for setting a person's goals
 * (§2A.6, §3.4, decision D15). Lists everyone you may track, ten to a page, with the
 * search box on top to narrow it.
 *
 * Reuses `listMembers` (already scoped to the viewer's LC or team) with a large page,
 * then keeps people with at least one role the viewer may track, and pages through
 * them here. Filtering first is why paging happens in the browser: the server's pages
 * would mostly hold people you can't track. This is an approximation of the server's
 * rule: the server checks again on every read and save. A server-side "people I can
 * track" search is Phase 2.
 */
import SearchIcon from '@mui/icons-material/Search'
import {
  Avatar,
  InputAdornment,
  Pagination,
  List,
  ListItemAvatar,
  ListItemButton,
  ListItemText,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import { useEffect, useState } from 'react'

import { useApi } from '../../api/ApiContext'
import type { MemberRole, MemberSummaryRow } from '../../api/types'
import { useAuth } from '../../auth/authContext'
import { trackableRoleIds } from '../../auth/permissions'
import { fullName, roleLabel } from '../../lib/labels'
import { useDebounced } from '../../lib/useDebounced'

/** People per page in the list. */
const PAGE_SIZE = 10
/** How many people one search reads before filtering; more than any LC has. */
const SEARCH_LIMIT = 500

export function PersonSearch({
  label = 'Search people you can track',
  onPick,
}: {
  label?: string
  /** The person and the roles of theirs the viewer may track, most relevant first. */
  onPick: (row: MemberSummaryRow, roles: MemberRole[]) => void
}) {
  const api = useApi()
  const { me, actor } = useAuth()
  const [search, setSearch] = useState('')
  const debouncedSearch = useDebounced(search)
  const [candidates, setCandidates] = useState<MemberSummaryRow[] | null>(null)
  const [page, setPage] = useState(1)

  useEffect(() => {
    if (!actor || !me) return
    let cancelled = false
    api.listMembers({ search: debouncedSearch, sort: null, page: 0, pageSize: SEARCH_LIMIT, lcId: null }).then(
      (result) => {
        if (cancelled) return
        setCandidates(result.rows.filter((row) => trackableRoleIds(actor, me.permissions, row).length > 0))
        setPage(1)
      },
      () => {
        // Couldn't load (e.g. mock-only data under real sign-in): no candidates, not a crash.
        if (!cancelled) setCandidates([])
      },
    )
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `actor`/`me` change together on sign-in only
  }, [api, debouncedSearch])

  if (!me || !actor) return null
  const pageCount = Math.max(1, Math.ceil((candidates?.length ?? 0) / PAGE_SIZE))
  const shown = (candidates ?? []).slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)

  const trackableRoles = (row: MemberSummaryRow) => {
    const ids = new Set(trackableRoleIds(actor, me.permissions, row))
    return row.roles.filter((role) => ids.has(role.membershipId))
  }

  return (
    <Stack spacing={1.5}>
      <TextField
        label={label}
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon /></InputAdornment> } }}
        sx={{ maxWidth: 420 }}
      />
      {candidates !== null && (
        <Typography color="text.secondary" aria-live="polite">
          {candidates.length === 0
            ? 'No data exists'
            : `${candidates.length} ${candidates.length === 1 ? 'person' : 'people'} you can track`}
        </Typography>
      )}
      {shown.length > 0 && (
        <List aria-label="Search results" dense sx={{ maxWidth: 560, bgcolor: 'background.paper' }}>
          {shown.map((row) => {
            const roles = trackableRoles(row)
            return (
              <ListItemButton key={row.personId} onClick={() => onPick(row, roles)}>
                <ListItemAvatar>
                  <Avatar>{(row.firstName[0] ?? '?').toUpperCase()}</Avatar>
                </ListItemAvatar>
                <ListItemText
                  primary={fullName(row.firstName, row.lastName)}
                  secondary={roles.map((r) => roleLabel(r.position, r.function)).join(', ')}
                />
              </ListItemButton>
            )
          })}
        </List>
      )}
      {pageCount > 1 && <Pagination count={pageCount} page={page} onChange={(_e, next) => setPage(next)} />}
    </Stack>
  )
}
