import asyncio
import logging
from contextlib import asynccontextmanager
from contextlib import suppress
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import delete, select, text

from .admin_routes import router as admin_router
from .auth_routes import router as auth_router
from .config import build_info, get_settings
from .db import SessionLocal, engine
from .gateway_routes import router as gateway_router
from .models import AuditLog, RequestLog, User
from .security import hash_password


settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("relaygate")


def bootstrap_database() -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == settings.initial_admin_username))
        if not user:
            db.add(
                User(
                    username=settings.initial_admin_username,
                    password_hash=hash_password(settings.initial_admin_password),
                    role="admin",
                )
            )
            db.commit()
            logger.info("Initial administrator account created")


def apply_log_retention() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        request_result = db.execute(
            delete(RequestLog).where(
                RequestLog.created_at < now - timedelta(days=settings.request_log_retention_days)
            )
        )
        audit_result = db.execute(
            delete(AuditLog).where(
                AuditLog.created_at < now - timedelta(days=settings.audit_log_retention_days)
            )
        )
        db.commit()
        if request_result.rowcount or audit_result.rowcount:
            logger.info(
                "Log retention removed request_rows=%s audit_rows=%s",
                request_result.rowcount,
                audit_result.rowcount,
            )


async def retention_worker() -> None:
    while True:
        await asyncio.sleep(6 * 60 * 60)
        try:
            await asyncio.to_thread(apply_log_retention)
        except Exception:
            logger.exception("Scheduled log retention failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    bootstrap_database()
    apply_log_retention()
    retention_task = asyncio.create_task(retention_worker())
    try:
        yield
    finally:
        retention_task.cancel()
        with suppress(asyncio.CancelledError):
            await retention_task


app = FastAPI(
    title=settings.app_name,
    version=build_info()["version"],
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(gateway_router)


@app.get("/health")
def health():
    return {"status": "ok", **build_info()}


@app.get("/ready")
def ready():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready"}
