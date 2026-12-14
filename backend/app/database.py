import logging
import re
from typing import Any, Dict, Optional
import certifi
from fastapi import HTTPException, status
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from .config import settings

logger = logging.getLogger("briefready.db")


class MongoManager:
    """Manages async MongoDB client and database lifecycle."""

    client: Optional[AsyncIOMotorClient] = None
    db: Optional[AsyncIOMotorDatabase] = None
    indexes_ready: bool = False


mongo = MongoManager()


def validate_mongo_uri(uri: str) -> Optional[str]:
    """Validate MongoDB URI configuration without exposing credentials."""
    cleaned = (uri or "").strip()
    if not cleaned:
        return "MONGODB_URI is not configured."
    if any(token in cleaned for token in ("<db_password>", "<password>", "<db_username>", "<username>")):
        return "MONGODB_URI contains placeholder credentials."
    if not cleaned.startswith(("mongodb://", "mongodb+srv://")):
        return "MONGODB_URI must use 'mongodb://' or 'mongodb+srv://' scheme."
    if settings.is_production and ("127.0.0.1" in cleaned or "localhost" in cleaned):
        return "Localhost MongoDB URI is not allowed when ENVIRONMENT=production."
    return None


def _sanitize_mongo_error(exc: Exception) -> str:
    msg = re.sub(r"://[^@\s]+@", "://***:***@", str(exc))
    code = getattr(exc, "code", None)
    return f"{type(exc).__name__} (code={code}): {msg}" if code is not None else f"{type(exc).__name__}: {msg}"


async def connect_to_mongo() -> None:
    """Initialize Motor client, verify connectivity with ping, and attempt index setup."""
    mongo.client = None
    mongo.db = None
    mongo.indexes_ready = False

    uri = (settings.mongodb_uri or "").strip()
    validation_error = validate_mongo_uri(uri)
    if validation_error:
        logger.error("MongoDB connection skipped: %s", validation_error)
        return

    client_kwargs: Dict[str, Any] = {
        "serverSelectionTimeoutMS": 10000,
        "connectTimeoutMS": 10000,
        "socketTimeoutMS": 20000,
        "retryWrites": True,
    }
    lower_uri = uri.lower()
    if uri.startswith("mongodb+srv://") or "tls=true" in lower_uri or "ssl=true" in lower_uri:
        client_kwargs["tlsCAFile"] = certifi.where()

    try:
        mongo.client = AsyncIOMotorClient(uri, **client_kwargs)
        mongo.db = mongo.client[settings.mongodb_db_name]
        await mongo.db.command("ping")
        await ensure_indexes(mongo.db)
        mongo.indexes_ready = True
        logger.info("Connected to MongoDB database '%s'.", settings.mongodb_db_name)
    except Exception as exc:
        mongo.indexes_ready = False
        logger.warning(
            "MongoDB not reachable at startup (%s). Will retry on requests.",
            _sanitize_mongo_error(exc),
        )


async def close_mongo_connection() -> None:
    """Close Motor client connection."""
    try:
        if mongo.client is not None:
            mongo.client.close()
    finally:
        mongo.client = None
        mongo.db = None
        mongo.indexes_ready = False


def get_db() -> AsyncIOMotorDatabase:
    """Return active database handle."""
    if mongo.db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not initialized. Verify MONGODB_URI and MongoDB Atlas connectivity.",
        )
    return mongo.db


async def ping_db() -> bool:
    """Ping MongoDB to verify live connectivity."""
    if mongo.db is None:
        return False
    try:
        await mongo.db.command("ping")
        if not mongo.indexes_ready:
            await ensure_indexes(mongo.db)
            mongo.indexes_ready = True
        return True
    except Exception:
        return False


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:
    """Create indexes across all BriefReady collections."""
    await db.users.create_index("id", unique=True)
    await db.users.create_index("email", unique=True)
    await db.users.create_index("role")

    await db.project_requests.create_index("id", unique=True)
    await db.project_requests.create_index("client_id")
    await db.project_requests.create_index("freelancer_id")
    await db.project_requests.create_index("status")

    await db.projects.create_index("id", unique=True)
    await db.projects.create_index("freelancer_id")
    await db.projects.create_index("client_id")
    await db.projects.create_index("client_email")
    await db.projects.create_index("status")

    await db.project_briefs.create_index("id", unique=True)
    await db.project_briefs.create_index("project_id", unique=True)

    await db.clarifications.create_index("id", unique=True)
    await db.clarifications.create_index([("project_id", 1), ("created_at", -1)])

    await db.deliverables.create_index("id", unique=True)
    await db.deliverables.create_index("project_id")

    await db.feature_proposals.create_index("id", unique=True)
    await db.feature_proposals.create_index("project_id")
    await db.feature_proposals.create_index("status")

    await db.scope_versions.create_index("id", unique=True)
    await db.scope_versions.create_index([("project_id", 1), ("version_number", 1)], unique=True)

    await db.notifications.create_index("id", unique=True)
    await db.notifications.create_index([("user_id", 1), ("created_at", -1)])

    await db.activity_logs.create_index("id", unique=True)
    await db.activity_logs.create_index([("project_id", 1), ("created_at", -1)])

    await db.estimation_configs.create_index("id", unique=True)
    await db.estimation_configs.create_index("scope_key", unique=True)

    await db.project_estimates.create_index("id", unique=True)
    await db.project_estimates.create_index([("project_id", 1), ("created_at", -1)])

    await db.risk_configs.create_index("id", unique=True)
    await db.risk_configs.create_index("scope_key", unique=True)

    await db.project_risk_assessments.create_index("id", unique=True)
    await db.project_risk_assessments.create_index([("project_id", 1), ("created_at", -1)])

    await db.project_risk_actions.create_index("id", unique=True)
    await db.project_risk_actions.create_index([("project_id", 1), ("risk_key", 1)], unique=True)

    await db.project_messages.create_index("id", unique=True)
    await db.project_messages.create_index([("project_id", 1), ("created_at", 1)])

    await db.project_ideas.create_index("id", unique=True)
    await db.project_ideas.create_index([("project_id", 1), ("created_at", -1)])
