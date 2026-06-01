from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import settings
from app.core.database import ensure_sqlite_writable, init_db
from app.ui_router import ui_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    ensure_sqlite_writable()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)
app.mount(
    "/static",
    StaticFiles(directory=(settings.base_dir / "app" / "static")),
    name="static",
)
app.include_router(ui_router)
app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/")
def healthcheck() -> dict[str, str]:
    """Basic health endpoint."""
    return {"status": "ok", "app": settings.app_name}
