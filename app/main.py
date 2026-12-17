from pathlib import Path
import asyncio
from contextlib import asynccontextmanager, suppress
from app.monitoring import watchdog

from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.admin import router as admin_router
from app.api.lab import router as lab_router
from app.api.memory import router as memory_router
from app.api.knowledge import router as knowledge_router
from app.api.whatsapp import router as whatsapp_router
from app.api.monitoring import router as monitoring_router
from app.api.personality import router as personality_router
from app.api.users import router as users_router
from app.core.config import settings


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(watchdog.run())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    lifespan=lifespan,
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
app.include_router(memory_router)
app.include_router(knowledge_router)
app.include_router(whatsapp_router)
app.include_router(monitoring_router)
app.include_router(personality_router)
app.include_router(users_router)

app.mount("/static", StaticFiles(directory=Path(__file__).resolve().parent / "web" / "static"), name="static")
