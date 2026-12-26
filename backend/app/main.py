"""ZIYO+ 2.0 FastAPI entrypoint: API + Telegram Bot + Telegram Mini App + Reminder Loop."""
import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import admin as admin_api
from app.api import auth as auth_api
from app.api import referral as referral_api
from app.api import services as services_api
from app.api import studio as studio_api
from app.core.config import get_settings
from app.core.database import async_session_maker, close_db, init_db
from app.services import seed as seed_service
from app.services import settings_service, studio_service
from app.services.ai.registry import provider_statuses
from app.services.telegram_bot import (
    bot_status,
    get_running_bot,
    start_telegram_bot,
    stop_telegram_bot,
)

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL, logging.INFO))
logger = logging.getLogger("ziyo")

_WEBAPP_DIR = Path(__file__).resolve().parent / "static" / "webapp"


def _run_alembic_if_present() -> bool:
    ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    if not ini.exists():
        return False
    try:
        from alembic.config import Config
        from alembic import command
        cfg = Config(str(ini))
        cfg.set_main_option("sqlalchemy.url", settings.DATABASE_URL)
        command.upgrade(cfg, "head")
        logger.info("Alembic migrations applied")
        return True
    except Exception as e:
        logger.warning("Alembic failed (%s), falling back to create_all", e)
        return False


async def _reminder_loop() -> None:
    while True:
        try:
            await asyncio.sleep(60)
            bot = get_running_bot()
            if bot is not None:
                await studio_service.dispatch_due_reminders(bot)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Reminder loop error: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not _run_alembic_if_present():
        await init_db()
    async with async_session_maker() as db:
        await seed_service.seed(db)
        await settings_service.hydrate_runtime_config(db)
    logger.info("ZIYO+ started. AI providers: %s", provider_statuses())
    bot_app = await start_telegram_bot()
    reminder_task = asyncio.create_task(_reminder_loop())
    try:
        yield
    finally:
        reminder_task.cancel()
        try:
            await reminder_task
        except asyncio.CancelledError:
            pass
        await stop_telegram_bot(bot_app)
        await close_db()


app = FastAPI(title=settings.APP_NAME, version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Ichki xato yuz berdi. Iltimos, keyinroq urinib ko'ring."})


@app.get("/health")
async def health():
    scheme = settings.DATABASE_URL.split("://")[0]
    providers = provider_statuses()
    real = [p for p in providers if not p["is_demo"] and p["configured"]]
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": "2.0.0",
        "database": scheme,
        "ai_mode": "real" if real else "demo",
        "ai_providers_configured": [p["provider"] for p in real],
        "webapp_url": settings_service.get_cached_webapp_url(),
        "telegram_bot": bot_status(),
    }


def _serve_webapp_index():
    index = _WEBAPP_DIR / "index.html"
    if index.exists():
        return FileResponse(str(index), media_type="text/html")
    return JSONResponse({
        "app": settings.APP_NAME,
        "slogan": "Bilim. Imkoniyat. Kelajak.",
        "docs": "/docs",
        "health": "/health",
    })


@app.get("/")
async def root():
    return _serve_webapp_index()


@app.get("/app")
@app.get("/webapp")
@app.get("/admin")
async def webapp_entry():
    return _serve_webapp_index()


_WEBAPP_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/webapp-assets", StaticFiles(directory=str(_WEBAPP_DIR)), name="webapp-assets")


prefix = settings.API_V1_PREFIX
app.include_router(auth_api.router, prefix=prefix)
app.include_router(services_api.router, prefix=prefix)
app.include_router(referral_api.router, prefix=prefix)
app.include_router(studio_api.router, prefix=prefix)
app.include_router(admin_api.router, prefix=prefix)

# Backwards-compatible short paths
app.include_router(auth_api.router, prefix="/api")
app.include_router(services_api.router, prefix="/api")
app.include_router(referral_api.router, prefix="/api")
app.include_router(studio_api.router, prefix="/api")
