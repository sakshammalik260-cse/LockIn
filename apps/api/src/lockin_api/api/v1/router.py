from typing import cast

from fastapi import APIRouter, Request, Response
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

from lockin_api.cache.client import CacheClient
from lockin_api.core.exceptions import DependencyUnavailable

router = APIRouter(tags=["Health"])


@router.get("/health")
@router.get("/health/live")
def liveness() -> dict[str, str]:
    return {"status": "healthy", "service": "lockin-api"}


@router.get(
    "/health/ready", responses={503: {"description": "Required dependency unavailable"}}
)
def readiness(request: Request, response: Response) -> dict[str, object]:
    # Synchronous route runs in FastAPI's worker pool, never blocking its event loop.
    database_ok = cache_ok = False
    engine = cast(Engine | None, getattr(request.app.state, "database_engine", None))
    cache = cast(CacheClient | None, getattr(request.app.state, "cache", None))
    if engine is not None:
        try:
            with engine.connect() as connection:
                database_ok = connection.execute(text("SELECT 1")).scalar_one() == 1
        except (SQLAlchemyError, DependencyUnavailable):
            pass
    if cache is not None:
        try:
            cache_ok = cache.ping()
        except DependencyUnavailable:
            pass
    ready = database_ok and cache_ok
    response.status_code = 200 if ready else 503
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "ready" if ready else "not_ready",
        "service": "lockin-api",
        "checks": {
            "database": "available" if database_ok else "unavailable",
            "cache": "available" if cache_ok else "unavailable",
        },
    }
