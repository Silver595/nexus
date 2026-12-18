from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from anyio import create_task_group, sleep
from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.assets.api import integrity_response
from app.assets.api import router as asset_router
from app.assets.catalog import router as catalog_router
from app.auth.api import PREFIX, AuthBoundary, is_inventory_path, router
from app.auth.passwords import dummy_hash
from app.config import Settings, load_settings
from app.credentials.api import router as credential_router
from app.credentials.vault import Vault
from app.licenses.api import router as license_router
from app.people.api import router as people_router
from app.spreadsheets.api import router as spreadsheet_router
from app.spreadsheets.store import expire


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

    vault = Vault(settings)

    def clean_expired_imports():
        try:
            with db.begin() as connection:
                expire(connection)
        except SQLAlchemyError:
            pass

    async def clean_imports_periodically():
        while True:
            await sleep(3600)
            await run_in_threadpool(clean_expired_imports)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            dummy_hash()
            async with create_task_group() as tasks:
                tasks.start_soon(clean_imports_periodically)
                try:
                    yield
                finally:
                    tasks.cancel_scope.cancel()
        finally:
            vault.close()
            db.dispose()

    app = FastAPI(
        title="NEXUS",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
    )
    app.state.db = db
    app.state.vault = vault
    app.state.settings = settings
    app.add_middleware(AuthBoundary, origin=settings.origin)
    app.include_router(router)
    app.include_router(spreadsheet_router)
    app.include_router(credential_router)
    app.include_router(asset_router)
    app.include_router(catalog_router)
    app.include_router(people_router)
    app.include_router(license_router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        if request.url.path.startswith(PREFIX + "/"):
            return JSONResponse(
                {"detail": "Invalid authentication input."}, status_code=422
            )
        if is_inventory_path(request.url.path):
            return JSONResponse(
                {
                    "detail": {
                        "code": "invalid_input",
                        "message": "Invalid inventory request.",
                    }
                },
                status_code=422,
            )
        return await request_validation_exception_handler(request, error)

    @app.exception_handler(IntegrityError)
    async def database_conflict(
        request: Request, error: IntegrityError
    ) -> JSONResponse:
        if is_inventory_path(request.url.path):
            return integrity_response(error)
        return JSONResponse({"detail": "Service unavailable."}, status_code=503)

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
            "/static", StaticFiles(directory=dist / "static"), name="frontend-assets"
        )

        @app.get("/", include_in_schema=False)
        @app.get("/sign-in", include_in_schema=False)
        @app.get("/account/password", include_in_schema=False)
        @app.get("/assets", include_in_schema=False)
        @app.get("/assets/{asset_path:path}", include_in_schema=False)
        @app.get("/categories", include_in_schema=False)
        @app.get("/categories/{category_path:path}", include_in_schema=False)
        @app.get("/credentials", include_in_schema=False)
        @app.get("/credentials/{credential_path:path}", include_in_schema=False)
        @app.get("/people", include_in_schema=False)
        @app.get("/people/{person_path:path}", include_in_schema=False)
        @app.get("/licenses", include_in_schema=False)
        @app.get("/licenses/{license_path:path}", include_in_schema=False)
        def frontend() -> FileResponse:
            return FileResponse(
                index,
                headers={
                    "Cache-Control": "no-cache",
                    "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
                    "Referrer-Policy": "no-referrer",
                    "X-Content-Type-Options": "nosniff",
                },
            )

    return app
