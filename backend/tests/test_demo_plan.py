"""The demo plan: who exists and what they record (MVP task 1.7). No database."""

from collections import Counter
from datetime import date
from random import Random
from statistics import mean

from app.core.weeks import week_of
from app.seeds.demo_plan import BASE_RATES, LCS, TERMS, DemoPerson, build_roster, weekly_value
from app.seeds.seed_metrics import METRICS

LC_CODES = {"USYD", "UNSW", "UTS", "MQ", "MU", "MON", "RMIT", "UWA"}


def _roster() -> list[DemoPerson]:
    return build_roster(Random(2026))


def _people_in(roster: list[DemoPerson], code: str) -> list[DemoPerson]:
    return [p for p in roster if p.lc_short_code == code]


def test_lcs_and_terms() -> None:
    assert {lc.short_code for lc in LCS} == LC_CODES | {"MC"}
    assert [(t.name, t.level) for t in TERMS] == [
        ("26.1", "lc"),
        ("26.2", "lc"),
        ("27.1", "lc"),
        ("27.2", "lc"),
        ("MC 2026/27", "mc"),
    ]


def test_roster_is_deterministic() -> None:
    assert build_roster(Random(2026)) == build_roster(Random(2026))


def test_roster_shape() -> None:
    roster = _roster()
    assert {p.lc_short_code for p in roster} == LC_CODES | {"MC"}

    mu = _people_in(roster, "MU")
    assert 40 <= len(mu) <= 50
    assert [p.position_key for p in mu].count("lcp") == 1
    assert {p.function_key for p in mu if p.position_key == "lcvp"} == {
        "ogv",
        "ogta",
        "bnm",
        "bd",
        "er",
        "fng",
        "mx",
    }

    for code in LC_CODES - {"MU"}:
        assert 6 <= len(_people_in(roster, code)) <= 9, code

    mc = _people_in(roster, "MC")
    assert len({p.email for p in mc}) == 9
    assert Counter(p.position_key for p in mc) == {"mcp": 1, "mcvp": 6, "mcd": 3}
    roles_by_email: dict[str, set[tuple[str, str | None]]] = {}
    for p in mc:
        roles_by_email.setdefault(p.email, set()).add((p.position_key, p.function_key))
    assert {("mcvp", "mx"), ("mcvp", "fng")} in list(roles_by_email.values())
    assert all(p.function_key is None for p in mc if p.position_key in {"mcp", "mcd"})

    assert 95 <= len({p.email for p in roster}) <= 115


def test_roster_is_fictional() -> None:
    roster = _roster()
    assert all(p.email.endswith("@demo.invalid") for p in roster)
    # One entry per role: only the MC double role shares an email.
    counts = Counter(p.email for p in roster)
    assert sorted(n for n in counts.values() if n > 1) == [2]


def test_teams_have_a_leader() -> None:
    roster = _roster()
    teams: dict[str, list[DemoPerson]] = {}
    for p in roster:
        if p.team is not None:
            teams.setdefault(p.team, []).append(p)

    assert len(teams) == 7
    for name, people in teams.items():
        assert [p.position_key for p in people].count("team_leader") == 1, name
        members = [p for p in people if p.position_key == "member"]
        assert 3 <= len(members) <= 4, name
        assert len({p.function_key for p in people}) == 1, name
        assert {p.lc_short_code for p in people} == {"MU"}, name


def test_leaders_continue_into_27_1() -> None:
    roster = _roster()
    leaders = [p for p in roster if p.position_key in {"lcp", "lcvp", "team_leader"}]
    assert all(p.continues for p in leaders)
    members = [p for p in roster if p.position_key == "member"]
    share = sum(p.continues for p in members) / len(members)
    assert 0.7 <= share <= 0.95


def test_every_active_metric_has_a_base_rate() -> None:
    active = {m.key for m in METRICS if m.active}
    assert active <= set(BASE_RATES)


def test_weekly_values_are_valid() -> None:
    rng = Random(1)
    october = week_of(date(2026, 10, 12))
    for metric in (m for m in METRICS if m.active):
        values = [
            weekly_value(rng, metric_key=metric.key, week=october, base=BASE_RATES[metric.key])
            for _ in range(500)
        ]
        recorded = [v for v in values if v is not None]
        assert 0.08 <= (len(values) - len(recorded)) / len(values) <= 0.22, metric.key
        assert all(v == int(v) for v in recorded), metric.key
        assert all(v >= metric.min for v in recorded), metric.key
        if metric.max is not None:
            assert all(v <= metric.max for v in recorded), metric.key
        if metric.key == "event_nps":
            assert all(20 <= v <= 70 for v in recorded)


def test_exam_weeks_dip() -> None:
    rng = Random(2)

    def week_mean(day: date) -> float:
        values = [
            weekly_value(rng, metric_key="ec_sat", week=week_of(day), base=10) for _ in range(200)
        ]
        return mean(v for v in values if v is not None)

    assert week_mean(date(2026, 11, 16)) < week_mean(date(2026, 10, 12))
    assert week_mean(date(2026, 12, 28)) < week_mean(date(2026, 10, 12))
