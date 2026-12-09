from pathlib import Path

from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.admin import router as admin_router
from app.api.lab import router as lab_router
from app.api.whatsapp import router as whatsapp_router
from app.core.config import settings


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=False,
    docs_url="/docs" if settings.app_env == "development" else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.app_env == "development" else None,
)

app.include_router(health_router)

app.include_router(admin_router)
app.include_router(lab_router)
app.include_router(whatsapp_router)

app.mount("/static", StaticFiles(directory=Path(__file__).resolve().parent / "web" / "static"), name="static")
