"""BioResearch Assistant — FastAPI application entry point."""

import logging
import os
import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import Request
from fastapi.responses import JSONResponse, Response
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.v1.endpoints import drs as drs_ep
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.deprecation import deprecation_headers
from app.core.limiter import limiter
from app.core.profile import is_demo_profile
from app.services.ferrum_backend import maybe_proxy_ferrum

# Configure logging before other imports that may log
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


def assert_testing_env_safe() -> None:
    """Refuse to start if TESTING=1 is set on a non-dev deployment.

    Import-time test doubles (Presidio, BLAST parser, pgvector) key off TESTING=1.
    That must never silently apply in production.
    """
    if os.environ.get("TESTING") == "1" and not get_settings().allows_unauthenticated_dev:
        raise RuntimeError(
            "TESTING=1 is set but DEPLOYMENT is not local|development|test. "
            "Refusing to start: test doubles would replace production implementations."
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan: startup and shutdown hooks."""
    assert_testing_env_safe()
    get_settings().assert_runtime_hardened()
    if is_demo_profile():
        import app.models  # noqa: F401
        from app.core.database import Base, get_engine_instance

        async with get_engine_instance().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Demo profile: SQLite schema ready, WES/DRS follow Ferrum when configured")
    logger.info("Starting BioResearch Assistant API")
    yield
    from app.services.llm_service import close_llm_service

    await close_llm_service()
    logger.info("Shutting down BioResearch Assistant API")


def create_application() -> FastAPI:
    """Create and configure the FastAPI application.

    Returns:
        FastAPI: Configured application instance.
    """
    settings = get_settings()
    settings.assert_runtime_hardened()

    # Tied to its own setting, not to dev mode. Coupling the API's description to
    # "unauthenticated local deploy" meant the document existed only where nobody
    # needed it: on the hardened demo, where integrators actually look, there was
    # none at all.
    expose_docs = settings.expose_api_docs
    app = FastAPI(
        title=settings.app_name,
        description=(
            "On-premise KI-System für Literature Mining, "
            "Bioinformatik-Pipelines und datenschutzfreundliche Pseudonymisierung"
        ),
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    cors_origins = list(settings.cors_origins)
    if "*" in cors_origins:
        if settings.is_production_runtime or not settings.allows_unauthenticated_dev:
            raise RuntimeError(
                "CORS_ORIGINS=* is forbidden outside explicit local/development/test deploys"
            )
        logger.warning("CORS wildcard (*) enabled only because DEPLOYMENT is local/dev/test")
    if settings.allows_unauthenticated_dev:
        for origin in (
            "http://localhost:5173",
            "http://localhost:3000",
            "http://127.0.0.1:5173",
            "http://127.0.0.1:3000",
        ):
            if origin not in cors_origins:
                cors_origins.append(origin)
    allow_origin_regex = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_origin_regex=allow_origin_regex,
        allow_credentials=True,
        allow_methods=[
            "GET",
            "POST",
            "PUT",
            "DELETE",
            "OPTIONS",
            "PATCH",
        ],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Origin",
            "X-Requested-With",
            "X-BRA-LLM",
        ],
    )

    @app.middleware("http")
    async def bra_llm_choice(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        from app.core.llm_choice import (
            LLM_CHOICE_HEADER,
            apply_request_choice,
            reset_request_choice,
        )

        token = apply_request_choice(request.headers.get(LLM_CHOICE_HEADER, ""))
        try:
            return await call_next(request)
        finally:
            reset_request_choice(token)

    @app.middleware("http")
    async def add_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.is_production_runtime or (
            settings.deployment and settings.deployment not in ("local", "development", "test", "")
        ):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
            )
        return response

    @app.middleware("http")
    async def ferrum_ga4gh_backend(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        proxied = await maybe_proxy_ferrum(request)
        response = proxied if proxied is not None else await call_next(request)
        for key, value in deprecation_headers(request.method, request.url.path).items():
            response.headers[key] = value
        return response

    @app.exception_handler(Exception)
    async def global_exception_handler(
        request: Request,
        exc: Exception,  # noqa: ANN001
    ) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        if settings.deployment in ("local", "development", "test"):
            return JSONResponse(
                status_code=500,
                content={"detail": str(exc)},
            )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    app.include_router(api_router)

    # WES is Ferrum's (ADR-043 profile `compute`): the Ferrum proxy above forwards
    # /ga4gh/wes/v1 when FERRUM_WES_URL or a service registry is set. Without it, say so.
    @app.api_route(
        "/ga4gh/wes/v1/{path:path}",
        methods=["GET", "POST", "PUT", "DELETE"],
        include_in_schema=False,
    )
    async def wes_needs_ferrum(path: str) -> JSONResponse:  # noqa: ARG001
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Workflows run on Ferrum's WES. Set FERRUM_WES_URL "
                "(docker-compose starts Ferrum's compute profile as service `ferrum`)."
            },
        )

    # Deprecated old places first: the spec route /objects/{id:path} would match them.
    app.include_router(drs_ep.legacy_router, prefix="/ga4gh/drs/v1")
    app.include_router(drs_ep.ext_router, prefix="/api/v1/drs")

    @app.get("/")
    async def root() -> dict[str, str | None]:
        """Root endpoint with API info."""
        return {
            "service": settings.app_name,
            "docs": "/docs" if expose_docs else None,
            "health": f"{settings.api_v1_prefix}/health",
        }

    return app


app = create_application()
