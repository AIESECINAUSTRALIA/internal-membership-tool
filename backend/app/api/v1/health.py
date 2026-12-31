"""`GET /api/v1/health`: is the API up? Used after a deploy and by uptime checks.

- **No sign-in and no database query.** It answers "is the app running?", not "is
  everything working?", so a slow database doesn't make the API look down.
- **Not called `/healthz`,** the usual name: Cloud Run reserves some paths ending in
  "z", and Google can answer them with its own 404 before the request reaches us
  (https://docs.cloud.google.com/run/docs/known-issues, "Reserved URL paths").
- **Under `/api`,** so Firebase Hosting already forwards it with everything else.
"""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def read_health() -> dict[str, str]:
    return {"status": "ok"}
