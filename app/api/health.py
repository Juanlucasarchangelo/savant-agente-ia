import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import settings


router = APIRouter(tags=["Health"])
logger = logging.getLogger(__name__)


def check_database() -> bool:
    from app.database.connection import test_connection

    return test_connection()


@router.get("/health")
def health():
    return {"status": "ok", "version": settings.app_version}


@router.get("/ready")
def readiness():
    try:
        connected = check_database()
    except Exception:
        logger.warning("Falha na verificacao de disponibilidade do MySQL")
        connected = False

    if not connected:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "unavailable"},
        )

    return {"status": "ready", "database": "ok"}
