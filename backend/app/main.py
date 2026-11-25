"""FastAPI application assembly for the physics/ranking engine."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# On Windows, importing NumPy/XGBoost before Torch can load a conflicting
# OpenMP runtime and make Torch's c10.dll fail during CPSS warm-up. Preload
# Torch while this module is still being assembled so the scientific stack
# cannot take that slot first. Keep the rest of the API available when the
# optional CPSS packages are absent or cannot be loaded.
if os.name == "nt":
    try:
        import torch as _torch_preloaded  # noqa: F401
    except (ImportError, OSError):
        pass

from .api import cpss, health, inference, legacy, stream
from .config import Settings
from .services.container import build_services
from .services.cpss import CpssRuntime
from .services.refresher import InputRefresher


def create_app(settings: Settings | None = None, database_path: str | None = None) -> FastAPI:
    settings = settings or Settings.from_env(database_path)
    services = build_services(settings)

    refresher = InputRefresher(services)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Keep the live inputs fresh on a clock rather than on the request
        # path.  Startup must never depend on a provider being reachable, so
        # the first tick happens inside the task, not here.
        if settings.background_refresh_enabled:
            refresher.start()
        try:
            yield
        finally:
            await refresher.stop()

    app = FastAPI(title="OrbiQT Sat-XAI Engine", version="3.0.0", lifespan=lifespan)
    app.state.services = services
    app.state.refresher = refresher
    # Constructed eagerly but loaded lazily: the policy's weights and vision
    # backbone are only pulled in when a CPSS endpoint is first used.
    app.state.cpss_runtime = CpssRuntime(settings)
    origins = settings.cors_origins or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=origins != ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        del request
        detail = exc.detail
        if isinstance(detail, dict):
            message = detail.get("message", str(detail))
            code = detail.get("code", "HTTP_ERROR")
            extra = detail.get("detail")
        else:
            message = str(detail)
            code = "HTTP_ERROR"
            extra = None
        body: dict[str, Any] = {"error": message, "code": code}
        if extra is not None:
            body["detail"] = extra
        return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)

    @app.exception_handler(KeyError)
    async def key_error_handler(request: Request, exc: KeyError):
        del request
        return JSONResponse(status_code=404, content={"error": str(exc).strip("'"), "code": "NOT_FOUND"})

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        del request
        return JSONResponse(status_code=400, content={"error": str(exc), "code": "BAD_REQUEST"})

    app.include_router(legacy.router)
    app.include_router(stream.router)
    app.include_router(inference.router)
    app.include_router(cpss.router)
    app.include_router(health.router)
    return app


app = create_app()
