import logging
from typing import Optional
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


async def connect_to_mongo() -> None:
    """Initialize Motor client and attempt index setup without crashing startup if DB is offline."""
    mongo.client = AsyncIOMotorClient(settings.mongodb_uri, serverSelectionTimeoutMS=10000)
    mongo.db = mongo.client[settings.mongodb_db_name]
    try:
        await ensure_indexes(mongo.db)
        mongo.indexes_ready = True
    except Exception as exc:
        mongo.indexes_ready = False
        logger.warning("MongoDB not reachable at startup (%s). Will retry on requests.", exc)


async def close_mongo_connection() -> None:
    """Close Motor client connection."""
    if mongo.client is not None:
        mongo.client.close()
        mongo.client = None
        mongo.db = None
        mongo.indexes_ready = False


def get_db() -> AsyncIOMotorDatabase:
    """Return active database handle."""
    if mongo.db is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not initialized. Ensure MongoDB is running.",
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
