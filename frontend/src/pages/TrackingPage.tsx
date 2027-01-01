import { Box, Chip, CircularProgress, Paper, Stack, Tab, Tabs, Typography } from '@mui/material'
import dayjs from 'dayjs'
import { useEffect, useState } from 'react'

import { useApi } from '../api/ApiContext'
import type { MemberRole, MemberSummaryRow, MembershipView, MyTrackingMembership } from '../api/types'
import { useAuth } from '../auth/authContext'
import { can, canTrackOthers, widestScope } from '../auth/permissions'
import { OptionToggleGroup } from '../components/OptionToggleGroup'
import { GoalEditor } from '../components/tracking/GoalEditor'
import { PersonSearch } from '../components/tracking/PersonSearch'
import { ScorecardGrid } from '../components/tracking/ScorecardGrid'
import { TeamWeekTable } from '../components/tracking/TeamWeekTable'
import { useDiscardGuard } from '../components/tracking/useDiscardGuard'
import { fullName, roleLabel, shortLabel } from '../lib/labels'
import { trackingOrder } from '../lib/tracking'

/** What a role is called in a switcher: its function ("oGV"), or its position for a
 * role without one. */
function switcherLabel(role: Pick<MembershipView, 'position' | 'function'>) {
  return role.function ? shortLabel(role.function.label) : role.position.label
}

/**
 * Track someone (§2A.6, §3.4): search within scope, pick a person, then pick which of
 * their trackable roles to view. The search is `PersonSearch` (decision D15).
 */
function TrackSomeone({ guard, onDirtyChange }: TrackingPanelProps) {
  const [selected, setSelected] = useState<{ row: MemberSummaryRow; roles: MemberRole[] } | null>(null)
  const [selectedRoleId, setSelectedRoleId] = useState<string | null>(null)

  if (selected) {
    const { roles } = selected
    const name = fullName(selected.row.firstName, selected.row.lastName)
    const activeRole = roles.find((r) => r.membershipId === selectedRoleId) ?? roles[0]
    return (
      <Stack spacing={2}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="h3" component="p">
            {name}
          </Typography>
          <Chip
            label="Change person"
            variant="outlined"
            onClick={() =>
              guard(() => {
                setSelected(null)
                setSelectedRoleId(null)
              })
            }
          />
        </Stack>
        {roles.length > 1 && (
          <OptionToggleGroup
            value={activeRole?.membershipId ?? null}
            options={roles.map((r) => ({
              value: r.membershipId,
              label: switcherLabel(r),
              ariaLabel: roleLabel(r.position, r.function),
            }))}
            onChange={(id) => guard(() => setSelectedRoleId(id))}
            ariaLabel={`${name}'s functions`}
          />
        )}
        {activeRole && (
          <>
            <Typography color="text.secondary" sx={{ maxWidth: '65ch' }}>
              {roleLabel(activeRole.position, activeRole.function)}. Numbers you enter here are recorded
              as entered by you.
            </Typography>
            <ScorecardGrid
              key={activeRole.membershipId}
              membershipId={activeRole.membershipId}
              label={`${name}'s numbers`}
              onDirtyChange={onDirtyChange}
            />
          </>
        )}
      </Stack>
    )
  }

  return (
    <PersonSearch
      onPick={(row, roles) => {
        setSelected({ row, roles })
        setSelectedRoleId(roles[0]?.membershipId ?? null)
      }}
    />
  )
}

interface TrackingPanelProps {
  /** Runs an action that would drop the grid, asking first if numbers aren't saved. */
  guard: (action: () => void) => void
  onDirtyChange: (dirty: boolean) => void
}

/** What a membership is called in the My tracking switcher: "oGV", or for one that
 * has ended but can still be fixed, "oGV (ended 30 Nov)". */
function myRoleLabel(m: MyTrackingMembership): string {
  const base = m.functionLabel ? shortLabel(m.functionLabel) : m.positionLabel
  return m.ended && m.endDate ? `${base} (ended ${dayjs(m.endDate).format('D MMM')})` : base
}

/** The same, in full for screen readers: "Member – Outgoing Global Volunteer (oGV) (ended 30 Nov)". */
function fullRoleLabel(m: MyTrackingMembership): string {
  const role = m.functionLabel ? `${m.positionLabel} – ${m.functionLabel}` : m.positionLabel
  return m.ended && m.endDate ? `${role} (ended ${dayjs(m.endDate).format('D MMM')})` : role
}

/**
 * My tracking: your own numbers, one membership at a time, the primary one first.
 * Includes memberships that ended recently: after a renewal (oGV Jun–Nov, then oGV
 * Dec–May) the old one's last weeks stay open until the end of the following month,
 * so they're offered as their own entry (Tech Lead, 2026-12-29).
 */
function MyTracking({ guard, onDirtyChange }: TrackingPanelProps) {
  const api = useApi()
  const [roles, setRoles] = useState<MyTrackingMembership[] | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    api.listMyTrackingMemberships().then(
      (found) => {
        if (!cancelled) setRoles(trackingOrder(found.filter((m) => !m.ended)).concat(found.filter((m) => m.ended)))
      },
      () => {
        if (!cancelled) setRoles([])
      },
    )
    return () => {
      cancelled = true
    }
  }, [api])

  if (roles === null) return <CircularProgress aria-label="Loading" />
  const active = roles.find((r) => r.id === selectedId) ?? roles[0] ?? null
  if (!active) return <Typography color="text.secondary">You have no active role to track yet.</Typography>
  return (
    <Stack spacing={2}>
      <OptionToggleGroup
        value={active.id}
        options={roles.map((r) => ({
          value: r.id,
          label: myRoleLabel(r),
          ariaLabel: fullRoleLabel(r),
        }))}
        onChange={(id) => guard(() => setSelectedId(id))}
        ariaLabel="Your functions"
      />
      {active.ended && active.endDate && (
        <Typography color="text.secondary" sx={{ maxWidth: '65ch' }}>
          This membership ended on {dayjs(active.endDate).format('D MMM YYYY')}. You can still fix its last weeks
          until the end of the following month.
        </Typography>
      )}
      <ScorecardGrid key={active.id} membershipId={active.id} label="Your numbers" onDirtyChange={onDirtyChange} />
    </Stack>
  )
}

/** The My team tab shows when there's a team to fill in: always for MC users (they
 * pick an LC first), otherwise when the server lists at least one team. */
function useHasTrackableTeams(): boolean {
  const api = useApi()
  const { me } = useAuth()
  const everyLc = me ? widestScope(me.permissions, 'kpi_record', 'create') === 'all' : false
  const [found, setFound] = useState(false)

  useEffect(() => {
    if (everyLc || !me) return
    let cancelled = false
    api.listTrackableTeams().then(
      (teams) => {
        if (!cancelled) setFound(teams.length > 0)
      },
      () => {
        if (!cancelled) setFound(false)
      },
    )
    return () => {
      cancelled = true
    }
  }, [api, me, everyLc])

  return everyLc || found
}

type TrackingTab = 'mine' | 'someone' | 'team' | 'goals'

/**
 * Tracking (spec §2A.6, MVP step 3): enter and view weekly numbers. Each tab shows
 * only if the signed-in person may use it. What's tracked depends on the function
 * (the metric catalog). Rules: docs/design/tracking-and-goals.md.
 */
export function TrackingPage() {
  const { me, actor } = useAuth()
  const [tab, setTab] = useState<TrackingTab>('mine')
  const [dirty, setDirty] = useState(false)
  const { guard, dialog } = useDiscardGuard(dirty)
  const hasTeams = useHasTrackableTeams()

  if (!me || !actor) return null
  const tabs: { value: TrackingTab; label: string }[] = [
    { value: 'mine', label: 'My tracking' },
    ...(canTrackOthers(me.permissions) ? [{ value: 'someone' as const, label: 'Track someone' }] : []),
    ...(hasTeams ? [{ value: 'team' as const, label: 'My team' }] : []),
    ...(can(me.permissions, 'kpi_goal', 'create') || can(me.permissions, 'function_goal', 'create')
      ? [{ value: 'goals' as const, label: 'Set goals' }]
      : []),
  ]
  const panelProps = { guard, onDirtyChange: setDirty }

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h1" component="h1">
          Tracking
        </Typography>
        <Typography color="text.secondary" sx={{ mt: 0.5, maxWidth: '65ch' }}>
          Enter your numbers each week. An empty box means not reported yet; enter 0 if there was
          nothing to report.
        </Typography>
      </Box>

      {tabs.length > 1 && (
        <Tabs
          value={tab}
          onChange={(_e, next: TrackingTab) => guard(() => setTab(next))}
          aria-label="Tracking"
          variant="scrollable"
          allowScrollButtonsMobile
        >
          {tabs.map((t) => (
            <Tab key={t.value} value={t.value} label={t.label} id={`tracking-tab-${t.value}`} aria-controls="tracking-panel" />
          ))}
        </Tabs>
      )}

      <Paper
        variant="outlined"
        role={tabs.length > 1 ? 'tabpanel' : 'region'}
        id="tracking-panel"
        aria-labelledby={tabs.length > 1 ? `tracking-tab-${tab}` : undefined}
        aria-label={tabs.length > 1 ? undefined : 'My tracking'}
        sx={{ p: { xs: 2, sm: 3 } }}
      >
        {tab === 'mine' && <MyTracking {...panelProps} />}
        {tab === 'someone' && <TrackSomeone {...panelProps} />}
        {tab === 'team' && <TeamWeekTable onDirtyChange={setDirty} />}
        {tab === 'goals' && <GoalEditor onDirtyChange={setDirty} />}
      </Paper>
      {dialog}
    </Stack>
  )
}
