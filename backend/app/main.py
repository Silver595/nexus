from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.auth.api import PREFIX, AuthBoundary, router
from app.auth.passwords import dummy_hash
from app.config import Settings, load_settings


class Health(BaseModel):
    status: Literal["ok", "unavailable"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    migration_config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
    expected_revision = ScriptDirectory.from_config(migration_config).get_current_head()
    if expected_revision is None:
        raise RuntimeError("Database migration head is missing")
    db = create_engine(
        settings.database_url,
        connect_args={"connect_timeout": 2, "options": "-c statement_timeout=2000"},
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=2,
        pool_timeout=2,
        hide_parameters=True,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            dummy_hash()
            yield
        finally:
            db.dispose()

    app = FastAPI(
        title="NEXUS",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
    )
    app.state.db = db
    app.state.settings = settings
    app.add_middleware(AuthBoundary, origin=settings.origin)
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        if request.url.path.startswith(PREFIX + "/"):
            return JSONResponse(
                {"detail": "Invalid authentication input."}, status_code=422
            )
        return await request_validation_exception_handler(request, error)

    @app.exception_handler(SQLAlchemyError)
    async def database_unavailable(_: Request, _error: SQLAlchemyError) -> JSONResponse:
        return JSONResponse({"detail": "Service unavailable."}, status_code=503)

    @app.get("/health/live")
    def live() -> Health:
        return Health(status="ok")

    @app.get("/health/ready", responses={503: {"model": Health}})
    def ready(response: Response) -> Health:
        response.headers["Cache-Control"] = "no-store"
        try:
            with db.connect() as connection:
                revision = connection.execute(
                    text("SELECT version_num FROM alembic_version")
                )
                if revision.scalar_one_or_none() == expected_revision:
                    return Health(status="ok")
        except SQLAlchemyError:
            pass
        response.status_code = 503
        return Health(status="unavailable")

    if settings.frontend_dist is not None:
        dist = settings.frontend_dist.resolve()
        index = dist / "index.html"
        if not index.is_file():
            raise RuntimeError("Frontend build is missing index.html")
        app.mount(
            "/assets", StaticFiles(directory=dist / "assets"), name="frontend-assets"
        )

        @app.get("/", include_in_schema=False)
        @app.get("/sign-in", include_in_schema=False)
        @app.get("/account/password", include_in_schema=False)
        def frontend() -> FileResponse:
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
