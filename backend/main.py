"""FastAPI application entrypoint with lifespan initialization, CORS, and error handling."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from backend.api.v1 import evaluation, handover, ingestion, leads, system
from backend.config import get_settings
from backend.database import db_session_scope, init_db
from backend.logging_config import configure_logging
from backend.models import ModelConfiguration, PromptVersion
from backend.prompts.registry import PROMPT_REGISTRY

logger = logging.getLogger(__name__)


def _seed_config_metadata() -> None:
    """Seed prompt_versions and model_configurations tables idempotently on startup."""
    settings = get_settings()
    with db_session_scope() as db:
        for version, spec in PROMPT_REGISTRY.items():
            exists = db.scalar(select(PromptVersion).where(PromptVersion.version == version))
            if exists is None:
                db.add(
                    PromptVersion(
                        version=version,
                        name=spec.name,
                        description=spec.description,
                        system_prompt=spec.system_prompt,
                        is_active=(version == settings.active_prompt_version),
                    )
                )
        model_exists = db.scalar(
            select(ModelConfiguration).where(ModelConfiguration.config_name == "primary")
        )
        if model_exists is None:
            db.add(
                ModelConfiguration(
                    config_name="primary",
                    provider=settings.llm_provider,
                    model_name=settings.ollama_model,
                    temperature=settings.llm_temperature,
                    timeout_seconds=settings.llm_timeout_seconds,
                    is_active=True,
                )
            )


def get_registered_routes(fastapi_app: FastAPI) -> list[tuple[list[str], str]]:
    """Return sorted (methods, full_path) pairs across direct routes and included routers."""
    routes: list[tuple[list[str], str]] = []
    for route in fastapi_app.routes:
        if hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                path = getattr(ctx, "path", None)
                methods = sorted(getattr(ctx, "methods", None) or [])
                if path:
                    routes.append((methods, path))
        elif hasattr(route, "path"):
            methods = sorted(getattr(route, "methods", None) or [])
            routes.append((methods, route.path))
    return sorted(routes, key=lambda item: item[1])


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db(settings.database_url)
    _seed_config_metadata()
    registered = get_registered_routes(fastapi_app)
    logger.info(
        "Prewise Lead Automation backend started (env=%s, route_count=%d)",
        settings.app_env,
        len(registered),
    )
    logger.info(
        "Registered routes: %s",
        [f"{','.join(methods)} {path}" for methods, path in registered],
    )
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Agentic AI Lead Automation System: Capture, Qualify, Score, Route, Follow Up or Hand Over.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=settings.cors_origin_regex or None,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept", "X-API-Key", "X-Webhook-Secret", "X-Hub-Signature-256"],
    )

    @app.exception_handler(Exception)
    async def safe_unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error. Please check server logs."},
        )

    @app.get("/", tags=["system"])
    def root_status() -> dict[str, str]:
        return {
            "status": "ok",
            "service": settings.app_name,
            "api_prefix": settings.api_prefix,
            "health": f"{settings.api_prefix}/health",
            "docs": "/docs",
        }

    prefix = settings.api_prefix
    app.include_router(ingestion.router, prefix=prefix)
    app.include_router(leads.router, prefix=prefix)
    app.include_router(handover.router, prefix=prefix)
    app.include_router(evaluation.router, prefix=prefix)
    app.include_router(system.router, prefix=prefix)
    return app


app = create_app()
