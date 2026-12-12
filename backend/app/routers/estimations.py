from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.estimation import (
    EstimateGenerateRequest,
    EstimationConfigInput,
    EstimationConfigOut,
    ProjectEstimateOut,
)
from ..services.audit_service import record_activity
from ..services.auth_service import new_id, utc_now_iso
from ..services.estimation_service import (
    generate_project_estimate,
    get_effective_estimation_config,
)
from ..services.risk_service import trigger_deterministic_risk_refresh
from ..services.ws_manager import ws_manager

router = APIRouter(tags=["Budget & Effort Estimation"])


@router.get("/api/estimates/config", response_model=EstimationConfigOut)
async def get_estimation_config(
    project_id: Optional[str] = Query(default=None),
    currency: str = Query(default="₹"),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Fetch active configurable hourly rates and estimation parameters."""
    if project_id:
        project = await get_authorized_project(project_id, current_user, db)
        currency = project.get("currency", currency) or currency
    return await get_effective_estimation_config(db, project_id=project_id, currency=currency)


@router.put("/api/estimates/config", response_model=EstimationConfigOut)
async def update_estimation_config(
    payload: EstimationConfigInput,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Save configurable hourly rates and estimation parameters (project-scoped or global)."""
    now = utc_now_iso()
    project = None
    if payload.project_id:
        project = await get_authorized_project(
            payload.project_id, current_user, db, require_freelancer_owner=True
        )
        scope_key = f"project:{payload.project_id}"
    else:
        scope_key = "global"

    existing = await db.estimation_configs.find_one({"scope_key": scope_key}, {"_id": 0})
    cfg_id = existing["id"] if existing else new_id()
    doc = {
        "id": cfg_id,
        "scope_key": scope_key,
        "project_id": payload.project_id,
        "currency": payload.currency.strip() or (project.get("currency", "₹") if project else "₹"),
        "hourly_rates": payload.hourly_rates.model_dump(),
        "hours_per_working_day": float(payload.hours_per_working_day),
        "parallel_team_factor": float(payload.parallel_team_factor),
        "contingency_percent": float(payload.contingency_percent),
        "is_custom": True,
        "updated_by": current_user["name"],
        "updated_at": now,
    }
    await db.estimation_configs.update_one(
        {"scope_key": scope_key},
        {"$set": doc},
        upsert=True,
    )

    if project:
        await record_activity(
            db,
            project_id=project["id"],
            project_name=project["name"],
            actor_id=current_user["id"],
            actor_name=current_user["name"],
            actor_role="freelancer",
            action="estimation_config_updated",
            summary=f"Updated estimation hourly rates & parameters ({doc['currency']})",
            metadata={"scope_key": scope_key},
        )
    return doc


@router.get("/api/projects/{project_id}/estimates", response_model=List[ProjectEstimateOut])
async def list_project_estimates(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """List saved estimation reports for a project (newest first)."""
    await get_authorized_project(project_id, current_user, db)
    return (
        await db.project_estimates.find({"project_id": project_id}, {"_id": 0})
        .sort("created_at", -1)
        .limit(50)
        .to_list(length=50)
    )


@router.get("/api/projects/{project_id}/estimates/latest", response_model=ProjectEstimateOut)
async def get_latest_project_estimate(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Fetch the most recent saved estimation report for a project."""
    await get_authorized_project(project_id, current_user, db)
    doc = await db.project_estimates.find_one(
        {"project_id": project_id},
        {"_id": 0},
        sort=[("created_at", -1)],
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No estimation report has been generated for this project yet.",
        )
    return doc


@router.post(
    "/api/projects/{project_id}/estimates/generate",
    response_model=ProjectEstimateOut,
    status_code=status.HTTP_201_CREATED,
)
async def generate_estimate(
    project_id: str,
    payload: EstimateGenerateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Analyze project requirements and generate/recalculate a transparent budget & effort estimate."""
    project = await get_authorized_project(project_id, current_user, db)
    override_dict = payload.override_config.model_dump() if payload.override_config else None

    doc = await generate_project_estimate(
        db,
        project=project,
        current_user=current_user,
        custom_requirements_text=payload.custom_requirements_text,
        confirmed_optional_modules=payload.confirmed_optional_modules,
        include_contingency=payload.include_contingency,
        override_config=override_dict,
    )

    currency = doc["currency"]
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role=current_user["role"],
        action="estimate_generated",
        summary=(
            f"Generated {doc['overall_complexity']} complexity estimate "
            f"({doc['total_engineering_hours']} hrs, "
            f"{currency}{doc['estimated_cost_min']:,.0f}–{currency}{doc['estimated_cost_max']:,.0f}, "
            f"{doc['budget_variance']['status']})"
        ),
        metadata={
            "estimate_id": doc["id"],
            "overall_complexity": doc["overall_complexity"],
            "total_engineering_hours": doc["total_engineering_hours"],
            "budget_variance_status": doc["budget_variance"]["status"],
            "timeline_status": doc["timeline_feasibility"]["status"],
        },
    )
    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="estimate_generated",
        actor=current_user,
        title=f"Feasibility Estimate Updated: {project['name']}",
        message=f"{doc['overall_complexity']} complexity ({doc['total_engineering_hours']} hrs, {doc['budget_variance']['status']}).",
        link=f"/projects/{project_id}/estimator",
        data={"estimate_id": doc["id"]},
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)
    return doc
