"""FastAPI application entrypoint for Smart Division."""

import time
from collections import defaultdict, deque

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import settings
from app.db.session import get_session
from app.routers import (
    assistant,
    auth,
    collaboration,
    constraints,
    editing_exports,
    expansion,
    gis,
    layouts,
    members,
    owners,
    parcels,
    projects,
    rules_hardening,
)


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Smart Division API — geometry-first multi-owner land subdivision workspace.",
    )

    rate_buckets: dict[str, deque[float]] = defaultdict(deque)

    @application.middleware("http")
    async def security_headers_and_rate_limit(request: Request, call_next) -> Response:
        client_key = request.client.host if request.client else "local"
        if request.url.path != "/health" and settings.rate_limit_per_minute > 0:
            now = time.monotonic()
            bucket = rate_buckets[client_key]
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= settings.rate_limit_per_minute:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Retry shortly."},
                )
            bucket.append(now)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(self), camera=(), microphone=()"
        )
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(auth.router)
    application.include_router(projects.router)
    application.include_router(members.router)
    application.include_router(owners.router)
    application.include_router(constraints.router)
    application.include_router(parcels.router)
    application.include_router(layouts.router)
    application.include_router(collaboration.router)
    application.include_router(assistant.router)
    application.include_router(editing_exports.router)
    application.include_router(expansion.router)
    application.include_router(rules_hardening.router)
    application.include_router(gis.router)

    @application.get("/health", tags=["system"])
    def health_check(session: Session = Depends(get_session)) -> dict[str, str]:
        """Verify API availability and database connectivity."""
        session.connection().execute(text("SELECT 1"))
        return {
            "status": "ok",
            "app": settings.app_name,
            "environment": settings.app_env,
            "database": "ok",
            "version": "1.0.0",
            "phase": "phase-8-rules-and-hardening",
        }

    return application


app = create_app()
