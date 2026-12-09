"""Local dev sign-in: sign in as any seeded person, without EXPA. LAPTOP ONLY.

- `GET  /auth/dev-personas` who you can sign in as
- `POST /auth/dev-login`    sign in as one of them, by email

Why this exists: EXPA sign-in gives each developer exactly one account, and EXPA may
not send the browser back to localhost at all. Without this, nothing can be tried
against the real backend as an LCVP, then an LCP, then an MCVP.

Why it is safe:

1. Both endpoints answer 404 unless DEV_LOGIN_ENABLED=true (off by default).
2. The app refuses to START with DEV_LOGIN_ENABLED=true unless APP_BASE_URL and
   FRONTEND_ORIGIN are both localhost (`check_dev_login_is_local`, app/config.py).
   A deployed environment always has a real https:// address, so it can't run this.
3. It applies the same "who may sign in" rules as the EXPA callback (app/api/v1/
   auth.py): the person exists, isn't anonymised or inactive, and has an active
   membership. It skips only the email-domain check, so seeds can use any domain.
4. The session it creates is an ordinary one: same cookie, same expiry, same audit
   trail (`auth.dev_login`), and the Origin check (app/main.py) still applies.

Read docs/auth.md, "Local dev sign-in".
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import DbSession
from app.api.v1.auth import COOKIE_NAME, _set_session_cookie
from app.config import get_settings
from app.core.audit import record_audit
from app.core.sessions import (
    activate_session,
    create_pending_session,
    get_valid_session,
    revoke_session,
)
from app.models.membership import Membership
from app.models.org import LC, Function, Position
from app.models.person import SIGN_IN_BLOCKED, Person
from app.repositories.membership import get_active_memberships_for_person
from app.schemas.dev_auth import DevLoginIn, DevPersonaOut

# Enough for any seeded data set; a long list is a sign of real data in a dev database.
MAX_PERSONAS = 100

# The same reason the EXPA callback gives (SignInError.NOT_ALLOCATED), for every
# refusal, so the answer never says whether the email exists.
NOT_ALLOCATED = "not_allocated"

# Placeholder `person.expa_id` for people signed in this way (see `dev_login`).
DEV_EXPA_ID_PREFIX = "dev-"


def require_dev_login() -> None:
    """Make both routes look like they don't exist unless the flag is on."""
    if not get_settings().dev_login_enabled:
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(tags=["auth"], dependencies=[Depends(require_dev_login)])


def _can_sign_in(db: Session, person: Person) -> bool:
    """The EXPA callback's rules: not anonymised or inactive, and an active membership."""
    if person.status in SIGN_IN_BLOCKED:
        return False
    return bool(get_active_memberships_for_person(db, person.id))


def _membership_label(db: Session, membership: Membership) -> str:
    """ "Position · Function · LC", leaving out the function when there is none."""
    position = db.get(Position, membership.position_id)
    lc = db.get(LC, membership.lc_id)
    function = db.get(Function, membership.function_id) if membership.function_id else None
    assert position is not None and lc is not None  # guaranteed by the foreign keys

    parts = [position.label]
    if function is not None:
        parts.append(function.label)
    parts.append(lc.name)
    return " · ".join(parts)


@router.get("/auth/dev-personas", response_model=list[DevPersonaOut])
def list_dev_personas(db: DbSession) -> list[DevPersonaOut]:
    people = db.execute(
        select(Person).where(Person.status.not_in(SIGN_IN_BLOCKED)).order_by(Person.full_name)
    ).scalars()

    personas: list[DevPersonaOut] = []
    for person in people:
        memberships = get_active_memberships_for_person(db, person.id)
        if not memberships:
            continue

        personas.append(
            DevPersonaOut(
                email=person.aiesec_email,
                full_name=person.full_name,
                memberships=[_membership_label(db, m) for m in memberships],
            )
        )
        if len(personas) == MAX_PERSONAS:
            break

    return personas


@router.post("/auth/dev-login", status_code=204)
def dev_login(body: DevLoginIn, request: Request, db: DbSession) -> Response:
    settings = get_settings()

    person = (
        db.execute(
            select(Person)
            .where(func.lower(Person.aiesec_email) == body.email.strip().lower())
            .order_by(Person.id)
            .limit(1)
        )
        .scalars()
        .first()
    )
    if person is None or not _can_sign_in(db, person):
        raise HTTPException(status_code=403, detail=NOT_ALLOCATED)

    # Signing in as someone new must end the previous session, not just forget its
    # cookie (the same as `/auth/login`).
    existing_token = request.cookies.get(COOKIE_NAME)
    if existing_token:
        existing = get_valid_session(db, existing_token)
        if existing is not None:
            revoke_session(db, existing)

    # Every request finds its person by `person.expa_id` (app/api/deps.py), and seeded
    # people have none until their first EXPA sign-in. Give them a placeholder that
    # can never be a real EXPA id (those are numbers). Side effect: a real EXPA
    # sign-in no longer matches this person by email; "Unlink EXPA" in the Admin
    # console clears it. Acceptable because only seeded people live on a laptop.
    if person.expa_id is None:
        person.expa_id = f"{DEV_EXPA_ID_PREFIX}{person.id}"

    # Sessions are only ever created from a pending row (app/core/sessions.py), so
    # take the same two steps as the EXPA flow, back to back.
    pending, _, _ = create_pending_session(db, ttl_hours=1)
    token = activate_session(
        db,
        session=pending,
        person_id=person.id,
        ttl_hours=settings.session_ttl_hours,
    )

    # No email in the audit entry: audit rows are permanent (spec §8.4).
    record_audit(
        db,
        action="auth.dev_login",
        resource_type="person",
        resource_id=person.id,
        actor_person_id=person.id,
        summary="Signed in with local dev login",
        diff={"allocated": True},
    )
    db.commit()

    response = Response(status_code=204)
    _set_session_cookie(response, COOKIE_NAME, token, settings.session_ttl_hours * 3600)
    return response
