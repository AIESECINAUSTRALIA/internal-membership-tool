"""Request and response bodies for the local dev sign-in (app/api/v1/dev_auth.py)."""

from pydantic import BaseModel


class DevLoginIn(BaseModel):
    email: str


class DevPersonaOut(BaseModel):
    """Someone you can sign in as. `memberships` are ready-to-show labels, e.g.
    "LC Vice President · oGV · Melbourne Uni"."""

    email: str
    full_name: str
    memberships: list[str]
