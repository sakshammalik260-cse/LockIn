import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from lockin_api.api.v1.router import router
from lockin_api.cache.client import create_cache_client
from lockin_api.core.config import Settings, load_settings
from lockin_api.db.engine import create_database_engine
from lockin_api.db.session import create_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    # Configuration and pooled clients are initialized by lifespan, not import.
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configured = settings if settings is not None else load_settings()
        logging.getLogger("lockin_api").setLevel(configured.log_level)
        application.state.settings = configured
        application.title = f"{configured.app_name} API"
        application.version = configured.app_version
        application.openapi_schema = None
        application.debug = configured.debug
        engine = create_database_engine(configured)
        try:
            cache = create_cache_client(configured)
            try:
                application.state.database_engine = engine
                application.state.session_factory = create_session_factory(engine)
                application.state.cache = cache
                yield
            finally:
                cache.close()
        finally:
            engine.dispose()
            application.state.session_factory = None
            application.state.database_engine = None
            application.state.cache = None

    application = FastAPI(
        title="LockIn API",
        description="AI-powered Student Operating System",
        version="0.1.0",
        lifespan=lifespan,
    )
    # CORS must be installed before middleware startup. Resolve configuration only
    # when explicitly supplied; the default app uses the lazy middleware below.
    application.add_middleware(ConfiguredCORS, settings=settings)
    application.include_router(router)

    @application.get("/")
    def root() -> dict[str, str]:
        configured = getattr(application.state, "settings", None)
        return {
            "application": configured.app_name if configured else "LockIn",
            "version": configured.app_version if configured else "0.1.0",
            "message": "PLAN. LEARN. BUILD. GROW.",
        }

    return application


class ConfiguredCORS:
    """Build CORS after lifespan configuration without doing I/O at import."""

    def __init__(self, app: ASGIApp, settings: Settings | None = None) -> None:
        self.app = app
        self.settings = settings
        self.middleware: CORSMiddleware | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # ASGI scope carries the FastAPI instance on requests; lifespan passes through.
        typed_scope = scope
        if typed_scope["type"] == "lifespan":
            await self.app(typed_scope, receive, send)
            return
        if self.middleware is None:
            configured = self.settings or getattr(
                typed_scope["app"].state, "settings", None
            )
            self.middleware = CORSMiddleware(
                self.app,
                allow_origins=configured.cors_origins if configured else [],
                allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                allow_headers=["Content-Type", "Authorization"],
                allow_credentials=False,
            )
        await self.middleware(typed_scope, receive, send)


app = create_app()


def run() -> None:
    """Native server launcher honoring validated host, port and log settings."""
    import uvicorn

    configured = load_settings()
    uvicorn.run(
        "lockin_api.main:app",
        host=configured.api_host,
        port=configured.api_port,
        log_level=configured.log_level.lower(),
    )
