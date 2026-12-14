from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from .config import settings
from .database import close_mongo_connection, connect_to_mongo, mongo, ping_db
from .services.demo_service import ensure_demo_accounts_seeded
from .routers import (
    activity,
    auth,
    briefs,
    clarifications,
    communications,
    dashboard,
    deliverables,
    estimations,
    freelancers,
    notifications,
    project_requests,
    projects,
    proposals,
    risks,
    versions,
    ws,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_to_mongo()
    if mongo.db is not None and await ping_db():
        try:
            await ensure_demo_accounts_seeded(mongo.db)
        except Exception:
            pass
    yield
    await close_mongo_connection()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="BriefReady — From Project Clarity to Continuous Scope Management.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(PyMongoError)
async def pymongo_exception_handler(request: Request, exc: PyMongoError):
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "Database service temporarily unavailable. Please try again in a moment.",
        },
    )


app.include_router(auth.router)
app.include_router(freelancers.router)
app.include_router(project_requests.router)
app.include_router(dashboard.router)
app.include_router(projects.router)
app.include_router(briefs.router)
app.include_router(clarifications.router)
app.include_router(deliverables.router)
app.include_router(proposals.router)
app.include_router(versions.router)
app.include_router(estimations.router)
app.include_router(risks.router)
app.include_router(communications.router)
app.include_router(notifications.router)
app.include_router(activity.router)
app.include_router(ws.router)


@app.get("/", tags=["Health"])
async def root():
    return {
        "service": "BriefReady API",
        "version": settings.app_version,
        "environment": settings.environment,
        "status": "ok",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health", tags=["Health"])
async def health_check():
    ai_configured = bool(settings.openai_api_key or settings.gemini_api_key) and settings.ai_mode != "rule_based"
    db_connected = await ping_db()
    return {
        "status": "ok" if db_connected else "degraded",
        "service": "BriefReady API",
        "version": settings.app_version,
        "environment": settings.environment,
        "database": "connected" if db_connected else "disconnected",
        "ai_mode": "live_llm" if ai_configured else "rule_based",
    }
