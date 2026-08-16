"""FastAPI application assembly for OrbiQT."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import calibration, commitments, contacts, datasets, inference, legacy, plans, products, snr, stream
from .config import Settings
from .jobs.scheduler import start_scheduler
from .services.dataset_jobs import DatasetJobManager
from .services.container import AppServices, build_services


def create_app(settings: Settings | None = None, database_path: str | None = None) -> FastAPI:
    settings = settings or Settings.from_env(database_path)
    services = build_services(settings)
    scheduler_holder: dict[str, Any] = {"scheduler": None}
    dataset_jobs = DatasetJobManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler_holder["scheduler"] = start_scheduler(services)
        yield
        scheduler = scheduler_holder.get("scheduler")
        if scheduler is not None:
            scheduler.shutdown(wait=False)
        dataset_jobs.shutdown()

    app = FastAPI(title="OrbiQT Sat-XAI Engine", version="2.0.0", lifespan=lifespan)
    app.state.services = services
    app.state.dataset_jobs = dataset_jobs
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
        return JSONResponse(status_code=404, content={"error": str(exc).strip("'"), "code": "NOT_FOUND"})

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"error": str(exc), "code": "BAD_REQUEST"})

    app.include_router(legacy.router)
    app.include_router(stream.router)
    app.include_router(products.router)
    app.include_router(contacts.router)
    app.include_router(plans.router)
    app.include_router(commitments.router)
    app.include_router(snr.router)
    app.include_router(calibration.router)
    app.include_router(datasets.router)
    app.include_router(inference.router)
    return app


app = create_app()
