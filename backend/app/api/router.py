"""Top-level API router mounting all versioned sub-routers."""

from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    attributes,
    auth,
    dev_auth,
    exchange,
    goals,
    health,
    lcs,
    me,
    members,
    memberships,
    people,
    positions_functions,
    reference,
    tracking,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(dev_auth.router)
api_router.include_router(members.router)
api_router.include_router(lcs.router)
api_router.include_router(positions_functions.router)
api_router.include_router(reference.router)
api_router.include_router(attributes.router)
api_router.include_router(me.router)
api_router.include_router(people.router)
api_router.include_router(memberships.router)
api_router.include_router(tracking.router)
api_router.include_router(goals.router)
api_router.include_router(exchange.router)
api_router.include_router(analytics.router)
