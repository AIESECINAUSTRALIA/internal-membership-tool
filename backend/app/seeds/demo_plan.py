"""The demo plan: who exists in the demo and what they record (MVP task 1.7).

This module is pure: no database. `seed_demo.py` writes what it decides.

**Everything here is fictional.** Names are drawn from the lists below, and every
email is at `@demo.invalid`, a domain that can never receive mail (RFC 2606). No
real person or number from the national sheet is used.

**Why the random seed is fixed:** the caller passes `random.Random(2026)`, so every
run gives the same people and the same numbers, and a demo rehearsed on one laptop
looks the same on another. The flip side: changing any rule here (a base rate, the
order people are drawn in) changes every number in the demo. That's fine, but
re-run `make seed-demo` on a fresh database afterwards.
"""

from dataclasses import dataclass
from datetime import date
from random import Random

from app.core.weeks import Week

DEMO_EMAIL_DOMAIN = "demo.invalid"


@dataclass(frozen=True)
class DemoLC:
    short_code: str
    name: str
    expa_office_id: int
    state: str | None
    is_mc: bool = False


@dataclass(frozen=True)
class DemoTerm:
    name: str
    start: date
    end: date
    level: str  # 'lc' or 'mc'


@dataclass(frozen=True)
class DemoPerson:
    """One role held by one person. The MC double role is two entries, same email."""

    email: str
    full_name: str
    lc_short_code: str
    position_key: str
    function_key: str | None
    team: str | None  # team name; teams exist only in MU
    continues: bool  # also has a 27.1 membership (LC people only)


# MVP doc section 3. Murdoch (MUR) is not seeded (Tech Lead, 2026-12-10).
LCS: list[DemoLC] = [
    DemoLC("MU", "University of Melbourne", 1496, "VIC"),
    DemoLC("RMIT", "RMIT University", 1702, "VIC"),
    DemoLC("MON", "Monash University", 610, "VIC"),
    DemoLC("UNSW", "UNSW Sydney", 590, "NSW"),
    DemoLC("USYD", "University of Sydney", 656, "NSW"),
    DemoLC("UTS", "University of Technology Sydney", 2852, "NSW"),
    DemoLC("MQ", "Macquarie University", 1534, "NSW"),
    DemoLC("UWA", "University of Western Australia", 671, "WA"),
    DemoLC("MC", "MC Australia", 1591, None, is_mc=True),
]

# LC terms: .1 = 1 Dec – 31 May, .2 = 1 Jun – 30 Nov. MC terms: 1 Aug – 31 Jul.
TERM_26_2 = DemoTerm("26.2", date(2026, 6, 1), date(2026, 11, 30), "lc")
TERM_27_1 = DemoTerm("27.1", date(2026, 12, 1), date(2027, 5, 31), "lc")
MC_TERM = DemoTerm("MC 2026/27", date(2026, 8, 1), date(2027, 7, 31), "mc")
TERMS: list[DemoTerm] = [
    DemoTerm("26.1", date(2025, 12, 1), date(2026, 5, 31), "lc"),
    TERM_26_2,
    TERM_27_1,
    DemoTerm("27.2", date(2027, 6, 1), date(2027, 11, 30), "lc"),
    MC_TERM,
]

# History starts with term 26.2 (decision 3 in the plan).
HISTORY_START = TERM_26_2.start

# Weekly base per person for every active metric (seed_metrics.METRICS).
# `instagram_followers` is a "latest" metric (a running total, not a weekly count),
# and `event_nps` is a score; both are handled separately in `weekly_value`.
BASE_RATES: dict[str, float] = {
    # Exchange
    "initial_contact": 12,
    "final_contact": 6,
    "ec_booked": 4,
    "ec_sat": 3,
    "ir_calls": 2,
    # Marketing: digital
    "accounts_engaged": 25,
    "national_socials_contribution": 1,
    "posts_created": 3,
    "newsletters_sent": 1,
    "faculty_contacts": 3,
    "brevo_emails": 40,
    "instagram_followers": 1800,
    # Marketing: events
    "event_su": 15,
    "event_attendance": 10,
    "event_nps": 45,
    "events_run": 1,
    "lecturers_contacted": 4,
    "lecture_bashes": 2,
    "hours_stalling": 3,
    "stalls": 1,
    # BD
    "bd_lead_gen": 8,
    "bd_lead_gen_fu": 5,
    "bd_lead_con": 3,
    "bd_meeting": 2,
    "bd_meeting_fu": 1,
    "bd_partner_showcase": 1,
    # ER
    "er_lead_gen": 6,
    "er_lead_gen_fu": 4,
    "er_lead_con": 2,
    "er_meeting": 2,
    "er_meeting_fu": 1,
    "er_partner_showcase": 1,
}

MISSED_WEEK_CHANCE = 0.15
EXAM_WEEKS = (date(2026, 11, 2), date(2026, 11, 29))
HOLIDAYS = (date(2026, 12, 21), date(2027, 1, 17))

FIRST_NAMES = [
    "Aria", "Ben", "Chloe", "Daniel", "Ella", "Felix", "Grace", "Harry", "Isla", "Jack",
    "Kira", "Liam", "Mia", "Noah", "Olivia", "Priya", "Quinn", "Ruby", "Sam", "Tara",
    "Umar", "Violet", "Will", "Xavier", "Yuki", "Zara", "Aisha", "Blake", "Cara", "Dev",
    "Emma", "Finn", "Hana", "Ivan", "Jade", "Kai", "Lena", "Max", "Nina", "Oscar",
]  # fmt: skip
LAST_NAMES = [
    "Anders", "Brooks", "Chen", "Dawson", "Evans", "Foster", "Gupta", "Hale", "Ito", "James",
    "Khan", "Lowe", "Morgan", "Nguyen", "Okafor", "Patel", "Quill", "Reyes", "Silva", "Tran",
    "Usman", "Vance", "Walsh", "Xu", "Young", "Zhou", "Baker", "Costa", "Doyle", "Ellis",
    "Fraser", "Grant", "Hart", "Iyer", "Jensen", "Kelly", "Lim", "Marsh", "Nash", "Park",
]  # fmt: skip

MEMBER_CONTINUES_CHANCE = 0.85


class _Names:
    """Draws unique fictional names, with an email for each."""

    def __init__(self, rng: Random, domain: str) -> None:
        self._rng = rng
        self._domain = domain
        self._used: set[tuple[str, str]] = set()

    def draw(self) -> tuple[str, str]:
        """(full_name, email). 1,600 combinations, so a retry is rare."""
        while True:
            pair = (self._rng.choice(FIRST_NAMES), self._rng.choice(LAST_NAMES))
            if pair not in self._used:
                self._used.add(pair)
                first, last = pair
                return f"{first} {last}", f"{first}.{last}@{self._domain}".lower()


def build_roster(rng: Random, *, email_domain: str = DEMO_EMAIL_DOMAIN) -> list[DemoPerson]:
    """Everyone in the demo (see "The demo" in the plan for the shape)."""
    names = _Names(rng, email_domain)
    roster: list[DemoPerson] = []

    def add(
        code: str,
        position: str,
        function: str | None,
        *,
        team: str | None = None,
        person: tuple[str, str] | None = None,
    ) -> tuple[str, str]:
        full_name, email = person or names.draw()
        if code == "MC":
            continues = False  # MC memberships already cover the whole MC term
        elif position == "member":
            continues = rng.random() < MEMBER_CONTINUES_CHANCE
        else:
            continues = True  # leaders stay, so dev sign-in as one shows today's data
        roster.append(DemoPerson(email, full_name, code, position, function, team, continues))
        return full_name, email

    # MU, in full.
    add("MU", "lcp", None)
    for function in ("ogv", "ogta", "bnm", "bd", "er", "fng", "mx"):
        add("MU", "lcvp", function)
    for function, label, team_count in (("ogv", "oGV", 3), ("ogta", "oGTa", 2), ("bnm", "BnM", 2)):
        for n in range(1, team_count + 1):
            team = f"{label} Team {n}"
            add("MU", "team_leader", function, team=team)
            for _ in range(rng.randint(3, 4)):
                add("MU", "member", function, team=team)
    for function in ("bd", "er"):
        for _ in range(2):
            add("MU", "member", function)

    # The other LCs: an LCP, two LCVPs and 3–6 members, no teams.
    for lc in LCS:
        if lc.short_code in {"MU", "MC"}:
            continue
        add(lc.short_code, "lcp", None)
        add(lc.short_code, "lcvp", "ogv")
        add(lc.short_code, "lcvp", "bnm")
        for _ in range(rng.randint(3, 6)):
            add(lc.short_code, "member", rng.choice(("ogv", "bnm")))

    # The MC: MCP, MCVPs (one of them holds MX and FnG), three regional directors.
    add("MC", "mcp", None)
    for function in ("bd", "bnm", "ogx", "od"):
        add("MC", "mcvp", function)
    double_role = add("MC", "mcvp", "mx")
    add("MC", "mcvp", "fng", person=double_role)
    for _region in ("NSW", "VIC", "WA"):
        add("MC", "mcd", None)

    return roster


def _term_progress(day: date) -> float:
    """0 at the start of an LC term, 1 at its end: numbers rise through a term."""
    term = TERM_27_1 if day >= TERM_27_1.start else TERM_26_2
    return (day - term.start).days / (term.end - term.start).days


def weekly_value(rng: Random, *, metric_key: str, week: Week, base: float) -> float | None:
    """One person's value for one metric in one week, or None for a missed week.

    - About 15% of weeks are missed (None).
    - `event_nps` is a score between 20 and 70.
    - `instagram_followers` is a running total: it grows slowly, about 0.4% a week.
    - Every other metric: the base, rising by up to 30% through the term, halved in
      exam weeks (2–29 Nov) and cut to 40% over the December holidays, with ±25%
      noise, rounded to a whole number.
    """
    if rng.random() < MISSED_WEEK_CHANCE:
        return None
    if metric_key == "event_nps":
        return float(rng.randint(20, 70))
    if metric_key == "instagram_followers":
        weeks_in = (week.start - HISTORY_START).days // 7
        return float(round(base * (1 + 0.004 * weeks_in) * rng.uniform(0.99, 1.01)))

    value = base * (0.85 + 0.3 * _term_progress(week.start))
    if EXAM_WEEKS[0] <= week.start <= EXAM_WEEKS[1]:
        value *= 0.5
    elif HOLIDAYS[0] <= week.start <= HOLIDAYS[1]:
        value *= 0.4
    value *= rng.uniform(0.75, 1.25)
    return float(max(0, round(value)))
