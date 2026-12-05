"""FastAPI application entrypoint for ATLAS-50."""

from contextlib import asynccontextmanager
import time

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api import (
    agents,
    analytics,
    audit,
    auth,
    clients,
    compliance,
    market,
    portfolios,
    reviews,
    risk,
    transactions,
)
from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import Client, CompliancePolicy
from app.database.seed import seed_all
from app.database.session import SessionLocal, get_db, init_db
from app.services.monitoring import (
    check_database_health,
    check_redis_health,
    get_queue_and_worker_status,
    metrics_collector,
)

logger = get_logger("atlas50.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize schema and deterministically seed baseline dataset on startup."""
    init_db()
    db = SessionLocal()
    try:
        seed_all(db)
        logger.info("ATLAS-50 database initialized and seeded.")
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ATLAS-50",
        description="Autonomous Multi-Agent Portfolio Intelligence, Risk Optimization & Zero-Breach Compliance Platform",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def telemetry_middleware(request: Request, call_next):
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
            lat = (time.perf_counter() - t0) * 1000.0
            metrics_collector.record(lat, is_error=response.status_code >= 500)
            return response
        except Exception:
            lat = (time.perf_counter() - t0) * 1000.0
            metrics_collector.record(lat, is_error=True)
            raise

    v1 = APIRouter(prefix="/api/v1")
    v1.include_router(auth.router)
    v1.include_router(clients.router)
    v1.include_router(market.router)
    v1.include_router(agents.router)
    v1.include_router(portfolios.router)
    v1.include_router(risk.router)
    v1.include_router(compliance.router)
    v1.include_router(transactions.router)
    v1.include_router(reviews.router)
    v1.include_router(audit.router)
    v1.include_router(analytics.router)
    app.include_router(v1)

    @app.get("/health", tags=["System"])
    def health(db: Session = Depends(get_db)):
        db_h = check_database_health(db)
        redis_h = check_redis_health()
        queue_h = get_queue_and_worker_status(db)
        return {
            "status": "ok" if db_h["status"] == "HEALTHY" else "degraded",
            "app": settings.app_name,
            "database": db_h,
            "redis": redis_h,
            "event_bus_mode": settings.event_bus_mode,
            "workers": queue_h,
        }

    @app.get("/ready", tags=["System"])
    def ready(db: Session = Depends(get_db)):
        db_h = check_database_health(db)
        client_count = db.query(Client).count()
        policy = db.query(CompliancePolicy).filter(CompliancePolicy.is_active.is_(True)).first()
        is_ready = db_h["status"] == "HEALTHY" and client_count >= 50 and policy is not None
        code = 200 if is_ready else 503
        return JSONResponse(
            status_code=code,
            content={
                "ready": is_ready,
                "database": db_h["status"],
                "seeded_clients": client_count,
                "active_policy": policy.policy_version if policy else None,
            },
        )

    @app.get("/metrics", tags=["System"])
    def metrics(db: Session = Depends(get_db)):
        summary = metrics_collector.summary()
        queue_h = get_queue_and_worker_status(db)
        db_h = check_database_health(db)
        redis_h = check_redis_health()
        return {
            "api": summary,
            "queue": queue_h,
            "database": db_h,
            "redis": redis_h,
        }

    return app


app = create_app()
