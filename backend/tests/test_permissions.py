"""Unit tests for permission resolution and hierarchy rules (Spec §3.1, §3.4, §3.6)."""

import pytest

from app.core.permissions import (
    POSITION_RANKS,
    PRESIDENT_FUNCTION_ONLY,
    PRESIDENT_HAS_NO_FUNCTION,
    MembershipContext,
    can_act_on_target,
    can_add_member,
    can_admin_manage_membership,
    can_edit_position,
    can_extend_term,
    can_manage_attribute,
    can_manage_lc,
    can_manage_person,
    can_move_to_team,
    can_set_goal,
    can_track,
    can_view_membership,
    function_for_position,
    position_level,
    resolve_widest_scope,
)


@pytest.fixture
def member_context() -> MembershipContext:
    # Rank 1: Member
    return MembershipContext(
        membership_id=1,
        person_id=10,
        lc_id=100,
        position_key="member",
        position_rank=1,
        function_id=5,
        team_id=20,
    )


@pytest.fixture
def tl_context() -> MembershipContext:
    # Rank 2: Team Leader
    return MembershipContext(
        membership_id=2,
        person_id=20,
        lc_id=100,
        position_key="team_leader",
        position_rank=2,
        function_id=5,
        team_id=20,
    )


@pytest.fixture
def lcvp_context() -> MembershipContext:
    # Rank 3: LCVP
    return MembershipContext(
        membership_id=3,
        person_id=30,
        lc_id=100,
        position_key="lcvp",
        position_rank=3,
        function_id=5,
    )


@pytest.fixture
def lcp_context() -> MembershipContext:
    # Rank 4: LCP (president exception: can_add_same_rank=True)
    return MembershipContext(
        membership_id=4,
        person_id=40,
        lc_id=100,
        position_key="lcp",
        position_rank=4,
        can_add_same_rank=True,
    )


@pytest.fixture
def mcvp_context() -> MembershipContext:
    # Rank 6: MCVP
    return MembershipContext(
        membership_id=5,
        person_id=50,
        lc_id=999,
        lc_type="MC",
        position_key="mcvp",
        position_rank=6,
    )


# ---------------------------------------------------------------------------
# Scope resolution tests
# ---------------------------------------------------------------------------


def test_resolve_widest_scope_for_tl(tl_context: MembershipContext) -> None:
    # A Team Leader sees their whole LC, but only adds and extends within their team.
    assert resolve_widest_scope([tl_context], "membership", "view") == "lc"
    assert resolve_widest_scope([tl_context], "membership", "create") == "team"
    assert resolve_widest_scope([tl_context], "membership", "edit") == "team"


def test_resolve_widest_scope_for_lcvp(lcvp_context: MembershipContext) -> None:
    # LCVP has 'lc' scope for adding and for changing memberships (Tech Lead, 2026-12-22).
    assert resolve_widest_scope([lcvp_context], "membership", "create") == "lc"
    assert resolve_widest_scope([lcvp_context], "membership", "edit") == "lc"


def test_resolve_widest_scope_multi_membership(
    tl_context: MembershipContext, lcvp_context: MembershipContext
) -> None:
    # Wider scope wins: lcvp gives 'lc', tl gives 'team' -> widest is 'lc'
    widest = resolve_widest_scope([tl_context, lcvp_context], "membership", "create")
    assert widest == "lc"


# ---------------------------------------------------------------------------
# Extend term tests (§3.4)
# ---------------------------------------------------------------------------


def test_extend_term_allowed_for_higher_rank(
    lcvp_context: MembershipContext, member_context: MembershipContext
) -> None:
    # LCVP (rank 3, function scope) outranks Member (rank 1, same function) -> Allowed
    assert can_extend_term([lcvp_context], member_context) is True


def test_extend_term_denied_for_equal_rank(
    tl_context: MembershipContext,
) -> None:
    # Team Leader trying to extend another Team Leader (equal rank) -> Denied
    target_tl = MembershipContext(
        membership_id=99,
        person_id=999,
        lc_id=100,
        position_key="team_leader",
        position_rank=2,
        function_id=5,
        team_id=20,
    )
    assert can_extend_term([tl_context], target_tl) is False


def test_extend_term_denied_for_self(lcvp_context: MembershipContext) -> None:
    # Nobody can extend their own term (Spec §3.4)
    assert can_extend_term([lcvp_context], lcvp_context) is False


# ---------------------------------------------------------------------------
# Move to team tests (§2A.5, §3.4)
# ---------------------------------------------------------------------------


def test_move_to_team_allowed_for_lcvp(
    lcvp_context: MembershipContext, member_context: MembershipContext
) -> None:
    # LCVP has team_member:edit at function scope -> Allowed
    assert can_move_to_team([lcvp_context], member_context) is True


def test_move_to_team_denied_for_team_leader(
    tl_context: MembershipContext, member_context: MembershipContext
) -> None:
    # Team Leaders do NOT have team_member:edit grant (Spec §2A.5: TL cannot move teams)
    assert can_move_to_team([tl_context], member_context) is False


# ---------------------------------------------------------------------------
# LCVP reach: any function of their LC (Tech Lead, 2026-12-22)
# ---------------------------------------------------------------------------

BNM_FUNCTION_ID = 6  # the LCVP fixture's own function is 5


def _target(
    position_key: str, *, lc_id: int = 100, function_id: int | None = BNM_FUNCTION_ID
) -> MembershipContext:
    return MembershipContext(
        membership_id=500 + POSITION_RANKS[position_key],
        person_id=5000 + lc_id,
        lc_id=lc_id,
        position_key=position_key,
        position_rank=POSITION_RANKS[position_key],
        function_id=function_id,
        team_id=77,
    )


def test_lcvp_can_extend_and_move_in_another_function(lcvp_context: MembershipContext) -> None:
    # An oGV LCVP extends and moves a BnM Member and a BnM TL in their own LC.
    for target in (_target("member"), _target("team_leader")):
        assert can_act_on_target([lcvp_context], target, "membership", "edit") is True
        assert can_act_on_target([lcvp_context], target, "team_member", "edit") is True


def test_lcvp_reach_stops_at_their_lc(lcvp_context: MembershipContext) -> None:
    other_lc_member = _target("member", lc_id=200)
    assert can_act_on_target([lcvp_context], other_lc_member, "membership", "edit") is False
    assert can_act_on_target([lcvp_context], other_lc_member, "team_member", "edit") is False


def test_lcvp_still_cannot_act_on_peers(lcvp_context: MembershipContext) -> None:
    bnm_lcvp = _target("lcvp")
    assert can_act_on_target([lcvp_context], bnm_lcvp, "membership", "edit") is False
    assert can_act_on_target([lcvp_context], bnm_lcvp, "team_member", "edit") is False


def test_lcvp_tracks_another_functions_member(lcvp_context: MembershipContext) -> None:
    bnm_member = _target("member")
    assert can_act_on_target([lcvp_context], bnm_member, "kpi_record", "create") is True
    assert can_act_on_target([lcvp_context], bnm_member, "kpi_record", "edit") is True
    other_lc_member = _target("member", lc_id=200)
    assert can_act_on_target([lcvp_context], other_lc_member, "kpi_record", "edit") is False


# ---------------------------------------------------------------------------
# Add member & President Exception tests (§3.4, §3.6)
# ---------------------------------------------------------------------------


def test_add_member_allowed_for_lower_rank(lcvp_context: MembershipContext) -> None:
    # LCVP (rank 3) adding Member (rank 1) in own LC -> Allowed
    allowed, msg = can_add_member(
        actor_memberships=[lcvp_context],
        target_lc_id=100,
        target_lc_type="LC",
        target_position_key="member",
        target_position_rank=1,
        target_position_level="lc",
        target_function_id=5,
    )
    assert allowed is True
    assert msg is None


def test_add_member_denied_for_higher_rank(lcvp_context: MembershipContext) -> None:
    # LCVP (rank 3) trying to add LCP (rank 4) -> Denied
    allowed, msg = can_add_member(
        actor_memberships=[lcvp_context],
        target_lc_id=100,
        target_lc_type="LC",
        target_position_key="lcp",
        target_position_rank=4,
        target_position_level="lc",
    )
    assert allowed is False
    assert msg is not None
    assert "higher rank" in msg.lower()


def test_president_exception_allowed_for_lcp(lcp_context: MembershipContext) -> None:
    # President Exception: LCP (rank 4) adding another LCP (rank 4) in own LC -> Allowed
    allowed, msg = can_add_member(
        actor_memberships=[lcp_context],
        target_lc_id=100,
        target_lc_type="LC",
        target_position_key="lcp",
        target_position_rank=4,
        target_position_level="lc",
    )
    assert allowed is True
    assert msg is None


def test_president_exception_denied_for_different_lc(lcp_context: MembershipContext) -> None:
    # LCP can only add in their OWN LC (Spec §3.4)
    allowed, msg = can_add_member(
        actor_memberships=[lcp_context],
        target_lc_id=200,  # Different LC
        target_lc_type="LC",
        target_position_key="lcp",
        target_position_rank=4,
        target_position_level="lc",
    )
    assert allowed is False


def test_level_mismatch_denied(lcp_context: MembershipContext) -> None:
    # Spec §3.6: Level must match entity type. Adding MC position into an LC is rejected.
    allowed, msg = can_add_member(
        actor_memberships=[lcp_context],
        target_lc_id=100,
        target_lc_type="LC",
        target_position_key="mcvp",
        target_position_rank=6,
        target_position_level="mc",
    )
    assert allowed is False
    assert msg is not None
    assert "level" in msg.lower()


def test_position_level_mc_keys() -> None:
    assert position_level("mcvp") == "mc"
    assert position_level("lcvp") == "lc"


def test_can_view_membership_lc_scope(
    lcvp_context: MembershipContext, member_context: MembershipContext
) -> None:
    other_lc = MembershipContext(
        membership_id=9,
        person_id=90,
        lc_id=101,
        position_key="member",
        position_rank=1,
        function_id=5,
    )
    assert can_view_membership([lcvp_context], member_context) is True
    assert can_view_membership([lcvp_context], other_lc) is False
    # A plain member has no membership:view grant at all
    assert can_view_membership([member_context], lcvp_context) is False
    assert can_view_membership([], member_context) is False


def test_team_leader_can_view_whole_own_lc_but_not_others(
    tl_context: MembershipContext, member_context: MembershipContext
) -> None:
    other_team_same_lc = MembershipContext(
        membership_id=11,
        person_id=110,
        lc_id=tl_context.lc_id,
        position_key="member",
        position_rank=1,
        function_id=99,
        team_id=777,
    )
    other_lc = MembershipContext(
        membership_id=12,
        person_id=120,
        lc_id=tl_context.lc_id + 1,
        position_key="member",
        position_rank=1,
        function_id=5,
        team_id=20,
    )
    assert can_view_membership([tl_context], other_team_same_lc) is True
    assert can_view_membership([tl_context], other_lc) is False
    # Viewing wider does not widen writes: extending still needs team scope.
    assert can_extend_term([tl_context], other_team_same_lc) is False


# ---------------------------------------------------------------------------
# LC management (spec §1.5): `manage` on `lc`, MC and admin positions only
# ---------------------------------------------------------------------------


def _context_for(position_key: str) -> MembershipContext:
    return MembershipContext(
        membership_id=1,
        person_id=1,
        lc_id=1,
        position_key=position_key,
        position_rank=POSITION_RANKS.get(position_key, 1),
    )


@pytest.mark.parametrize("position_key", ["mcd", "mcvp", "mcp", "admin"])
def test_mc_and_admin_positions_can_manage_lcs(position_key: str) -> None:
    assert can_manage_lc([_context_for(position_key)]) is True


@pytest.mark.parametrize("position_key", ["member", "team_leader", "lcvp", "lcp"])
def test_lc_level_positions_cannot_manage_lcs(position_key: str) -> None:
    assert can_manage_lc([_context_for(position_key)]) is False


def test_actor_without_memberships_cannot_manage_lcs() -> None:
    assert can_manage_lc([]) is False


@pytest.mark.parametrize("position_key", ["mcd", "mcvp", "mcp", "admin"])
def test_mc_and_admin_positions_can_manage_attributes(position_key: str) -> None:
    assert can_manage_attribute([_context_for(position_key)]) is True


@pytest.mark.parametrize("position_key", ["member", "team_leader", "lcvp", "lcp"])
def test_lc_level_positions_cannot_manage_attributes(position_key: str) -> None:
    assert can_manage_attribute([_context_for(position_key)]) is False


def test_actor_without_memberships_cannot_manage_attributes() -> None:
    assert can_manage_attribute([]) is False


# ---------------------------------------------------------------------------
# Admin console: people and memberships (DEV-47)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("position_key", ["mcd", "mcvp", "mcp", "admin"])
def test_mc_and_admin_positions_can_manage_people(position_key: str) -> None:
    assert can_manage_person([_context_for(position_key)]) is True


@pytest.mark.parametrize("position_key", ["member", "team_leader", "lcvp", "lcp"])
def test_lc_level_positions_cannot_manage_people(position_key: str) -> None:
    assert can_manage_person([_context_for(position_key)]) is False
    allowed, _ = can_admin_manage_membership(
        [_context_for(position_key)],
        target_person_id=2,
        target_position_key="member",
        target_position_rank=0,
        target_lc_id=1,
        adding=True,
    )
    assert allowed is False


def _admin_check(
    actor: MembershipContext, *, key: str, rank: int, person_id: int = 2, adding: bool = True
) -> tuple[bool, str | None]:
    return can_admin_manage_membership(
        [actor],
        target_person_id=person_id,
        target_position_key=key,
        target_position_rank=rank,
        target_lc_id=actor.lc_id,
        adding=adding,
    )


def test_admin_membership_changes_follow_the_hierarchy_rule() -> None:
    mcd = _context_for("mcd")
    assert _admin_check(mcd, key="lcp", rank=4) == (True, None)
    assert _admin_check(mcd, key="mcd", rank=5)[0] is False
    assert _admin_check(mcd, key="mcvp", rank=6)[0] is False


def test_nobody_changes_their_own_memberships_on_the_admin_console() -> None:
    mcp = _context_for("mcp")
    allowed, reason = _admin_check(mcp, key="member", rank=1, person_id=mcp.person_id)
    assert allowed is False
    assert reason == "You can't change your own memberships."


def test_president_exception_applies_to_adding_only() -> None:
    mcp = MembershipContext(
        membership_id=1,
        person_id=1,
        lc_id=1,
        position_key="mcp",
        position_rank=7,
        can_add_same_rank=True,
    )
    assert _admin_check(mcp, key="mcp", rank=7, adding=True) == (True, None)
    assert _admin_check(mcp, key="mcp", rank=7, adding=False)[0] is False


# ---------------------------------------------------------------------------
# Editing positions (DEV-0049, spec §3.4): you may only change a position ranked
# below your own, and only give it a rank below your own. So an MCD can't
# out-rank the MCP, and nobody can raise a position to their own level.
# ---------------------------------------------------------------------------


def _context_with_rank(rank: int) -> MembershipContext:
    return MembershipContext(
        membership_id=1, person_id=1, lc_id=1, position_key="test", position_rank=rank
    )


@pytest.mark.parametrize(
    ("actor_rank", "current_rank", "new_rank", "allowed"),
    [
        (5, 7, None, False),  # MCD renaming the MCP position
        (5, 5, None, False),  # MCD editing their own position
        (5, 4, 6, False),  # MCD lifting LCP above themselves
        (5, 4, 5, False),  # MCD lifting LCP to their own rank
        (5, 4, 3, True),  # MCD moving LCP down
        (5, 4, None, True),  # MCD renaming LCP
        (5, None, 4, True),  # creating a position below yourself
        (5, None, 5, False),  # creating a position at your own rank
        (5, None, None, True),  # a legacy position with no rank yet
        (8, 7, 7, True),  # the admin position can edit the MCP
    ],
)
def test_can_edit_position(
    actor_rank: int, current_rank: int | None, new_rank: int | None, allowed: bool
) -> None:
    result = can_edit_position(
        [_context_with_rank(actor_rank)], current_rank=current_rank, new_rank=new_rank
    )

    assert result is allowed


def test_can_edit_position_uses_highest_membership() -> None:
    contexts = [_context_with_rank(3), _context_with_rank(6)]

    assert can_edit_position(contexts, current_rank=5, new_rank=None) is True


def test_nobody_without_a_membership_can_edit_positions() -> None:
    assert can_edit_position([], current_rank=None, new_rank=1) is False


# ---------------------------------------------------------------------------
# Presidents have no function (Tech Lead, 2026-12-24)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sent", [None, "", "president"])
def test_president_gets_no_function(sent: str | None) -> None:
    assert function_for_position("lcp", sent) == (None, None)
    assert function_for_position("mcp", sent) == (None, None)


def test_president_cannot_hold_another_function() -> None:
    assert function_for_position("lcp", "ogv") == (None, PRESIDENT_HAS_NO_FUNCTION)


def test_only_presidents_take_the_president_key() -> None:
    assert function_for_position("lcvp", "president") == (None, PRESIDENT_FUNCTION_ONLY)


def test_other_positions_keep_their_function() -> None:
    assert function_for_position("member", "ogv") == ("ogv", None)
    assert function_for_position("member", None) == (None, None)


# ---------------------------------------------------------------------------
# Tracking (§2A.6, §3.4) and goal setting (MVP section 11, plan D9/D10)
# ---------------------------------------------------------------------------


BNM = 6  # a second function in LC 100 (member_context etc. use function 5)


def _ctx(**overrides: object) -> MembershipContext:
    """A member of LC 100, function 5, team 20, unless overridden."""
    values: dict[str, object] = {
        "membership_id": 70,
        "person_id": 700,
        "lc_id": 100,
        "position_key": "member",
        "position_rank": 1,
        "function_id": 5,
        "team_id": 20,
    }
    values.update(overrides)
    return MembershipContext(**values)  # type: ignore[arg-type]


def test_member_can_track_own_membership_as_self(member_context: MembershipContext) -> None:
    for action in ("view", "create", "edit"):
        assert can_track([member_context], member_context, action, actor_person_id=10) == "self"


def test_self_still_allowed_on_own_ended_membership(member_context: MembershipContext) -> None:
    # The ended membership isn't among the actor's active ones; the person matches.
    ended = _ctx(membership_id=71, person_id=10)
    assert can_track([member_context], ended, "edit", actor_person_id=10) == "self"


def test_self_needs_some_active_membership() -> None:
    ended = _ctx(membership_id=71, person_id=10)
    assert can_track([], ended, "edit", actor_person_id=10) is None


def test_member_cannot_track_a_peer(member_context: MembershipContext) -> None:
    assert can_track([member_context], _ctx(), "view", actor_person_id=10) is None


def test_tl_tracks_member_of_own_team_as_leader(
    tl_context: MembershipContext, member_context: MembershipContext
) -> None:
    assert can_track([tl_context], member_context, "edit", actor_person_id=20) == "leader"


def test_tl_tracks_member_who_moved_team_for_earlier_week(tl_context: MembershipContext) -> None:
    # Built as of the week entered (team 20), not today's team.
    as_of_week = _ctx(team_id=20)
    assert can_track([tl_context], as_of_week, "edit", actor_person_id=20) == "leader"


def test_tl_cannot_track_member_of_another_team(tl_context: MembershipContext) -> None:
    assert can_track([tl_context], _ctx(team_id=21), "edit", actor_person_id=20) is None


def test_lcvp_tracks_member_of_any_function_in_lc(lcvp_context: MembershipContext) -> None:
    target = _ctx(function_id=BNM, team_id=30)
    assert can_track([lcvp_context], target, "create", actor_person_id=30) == "leader"


def test_lcvp_cannot_track_another_lcvp(lcvp_context: MembershipContext) -> None:
    other = _ctx(position_key="lcvp", position_rank=3, function_id=BNM, team_id=None)
    assert can_track([lcvp_context], other, "view", actor_person_id=30) is None


def test_two_memberships_self_for_either() -> None:
    ogx = _ctx(membership_id=80, person_id=800)
    bnm = _ctx(membership_id=81, person_id=800, function_id=BNM, team_id=31)
    assert can_track([ogx, bnm], bnm, "create", actor_person_id=800) == "self"
    someone_else = _ctx(membership_id=82, person_id=801, function_id=BNM, team_id=31)
    assert can_track([ogx, bnm], someone_else, "create", actor_person_id=800) is None


def test_member_has_no_goal_grant(member_context: MembershipContext) -> None:
    assert not can_set_goal([member_context], level="member", lc_id=100, target=_ctx())
    assert not can_set_goal([member_context], level="team", lc_id=100, function_id=5, team_id=20)
    assert not can_set_goal([member_context], level="function", lc_id=100, function_id=5)


def test_lcvp_sets_own_function_goal_not_other_function(lcvp_context: MembershipContext) -> None:
    assert can_set_goal([lcvp_context], level="function", lc_id=100, function_id=5)
    assert not can_set_goal([lcvp_context], level="function", lc_id=100, function_id=BNM)


def test_lcvp_function_goal_not_widened_by_a_lower_membership(
    lcvp_context: MembershipContext,
) -> None:
    # An oGV LCVP who is also a BnM member doesn't get the BnM function goal.
    bnm_member = _ctx(membership_id=72, person_id=30, function_id=BNM, team_id=31)
    assert not can_set_goal(
        [lcvp_context, bnm_member], level="function", lc_id=100, function_id=BNM
    )


def test_lcvp_sets_team_and_member_goals_in_any_function(lcvp_context: MembershipContext) -> None:
    assert can_set_goal([lcvp_context], level="team", lc_id=100, function_id=BNM, team_id=31)
    target = _ctx(function_id=BNM, team_id=31)
    assert can_set_goal([lcvp_context], level="member", lc_id=100, target=target)


def test_lcp_sets_any_function_goal_in_own_lc_only(lcp_context: MembershipContext) -> None:
    assert can_set_goal([lcp_context], level="function", lc_id=100, function_id=BNM)
    assert not can_set_goal([lcp_context], level="function", lc_id=101, function_id=BNM)


def test_tl_sets_own_team_goal_not_other_team(tl_context: MembershipContext) -> None:
    assert can_set_goal([tl_context], level="team", lc_id=100, function_id=5, team_id=20)
    assert not can_set_goal([tl_context], level="team", lc_id=100, function_id=5, team_id=21)
    assert not can_set_goal([tl_context], level="function", lc_id=100, function_id=5)


def test_tl_sets_member_goal_for_own_team_member(
    tl_context: MembershipContext, member_context: MembershipContext
) -> None:
    assert can_set_goal([tl_context], level="member", lc_id=100, target=member_context)
    assert not can_set_goal([tl_context], level="member", lc_id=100, target=_ctx(team_id=21))


def test_nobody_sets_own_member_goal(lcvp_context: MembershipContext) -> None:
    assert not can_set_goal([lcvp_context], level="member", lc_id=100, target=lcvp_context)


def test_member_goal_target_must_be_in_the_lc(lcvp_context: MembershipContext) -> None:
    assert not can_set_goal([lcvp_context], level="member", lc_id=100, target=_ctx(lc_id=101))


def test_mcvp_sets_goals_in_any_lc(mcvp_context: MembershipContext) -> None:
    assert can_set_goal([mcvp_context], level="function", lc_id=101, function_id=BNM)
    assert can_set_goal([mcvp_context], level="team", lc_id=101, function_id=BNM, team_id=40)
    assert can_set_goal([mcvp_context], level="member", lc_id=101, target=_ctx(lc_id=101))


def test_tl_who_is_also_a_member_elsewhere_cannot_track_peers_on_the_member_team() -> None:
    """A TL of oGX team 100 who is a plain BnM Member of team 200: their TL `team`
    scope belongs to team 100, so a BnM teammate (a Member, ranked below a TL) is
    still not theirs to track. Found in the final review, 2026-12-28."""
    tl = _ctx(
        membership_id=1,
        person_id=10,
        position_key="team_leader",
        position_rank=2,
        function_id=5,
        team_id=100,
    )
    mem = _ctx(membership_id=2, person_id=10, function_id=6, team_id=200)
    peer = _ctx(membership_id=3, person_id=11, function_id=6, team_id=200)
    own_team_member = _ctx(membership_id=4, person_id=12, function_id=5, team_id=100)

    for action in ("view", "create", "edit"):
        assert can_track([tl, mem], peer, action, actor_person_id=10) is None
        assert can_track([tl, mem], own_team_member, action, actor_person_id=10) == "leader"
