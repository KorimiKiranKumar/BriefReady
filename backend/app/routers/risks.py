from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.risk import (
    ProjectRiskAssessmentOut,
    RiskActionUpdateRequest,
    RiskAnalyzeRequest,
    RiskConfigInput,
    RiskConfigOut,
)
from ..services.audit_service import create_notification, record_activity, resolve_client_user_id
from ..services.auth_service import new_id
from ..services.risk_service import (
    DEFAULT_WEIGHTS,
    generate_risk_assessment,
    get_effective_risk_config,
)
from ..services.ws_manager import ws_manager

router = APIRouter(tags=["Project Risk & Failure Prediction"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("/api/risks/config", response_model=RiskConfigOut)
async def get_risk_config(
    project_id: Optional[str] = Query(default=None),
    user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    if project_id:
        await get_authorized_project(project_id, user, db)
    cfg = await get_effective_risk_config(db, project_id=project_id)
    return RiskConfigOut(**cfg)


@router.put("/api/risks/config", response_model=RiskConfigOut)
async def update_risk_config(
    payload: RiskConfigInput,
    user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    if payload.project_id:
        await get_authorized_project(payload.project_id, user, db, require_freelancer_owner=True)

    scope_key = f"project:{payload.project_id}" if payload.project_id else "global"
    existing = await db.risk_configs.find_one({"scope_key": scope_key}, {"_id": 0})
    now = _now_iso()
    weights = payload.weights.model_dump()
    if sum(weights.values()) <= 0:
        raise HTTPException(status_code=400, detail="Sum of risk weights must be greater than zero.")

    doc = {
        "id": existing["id"] if existing else new_id(),
        "scope_key": scope_key,
        "project_id": payload.project_id,
        "weights": weights,
        "updated_by_id": user["id"],
        "updated_at": now,
    }
    await db.risk_configs.update_one(
        {"scope_key": scope_key},
        {"$set": doc},
        upsert=True,
    )
    return RiskConfigOut(**doc)


@router.get("/api/projects/{project_id}/risks", response_model=List[ProjectRiskAssessmentOut])
async def list_project_risks(
    project_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, user, db)
    cursor = db.project_risk_assessments.find({"project_id": project_id}, {"_id": 0}).sort("created_at", -1)
    docs = await cursor.to_list(length=50)
    return [ProjectRiskAssessmentOut(**doc) for doc in docs]


@router.get("/api/projects/{project_id}/risks/latest", response_model=Optional[ProjectRiskAssessmentOut])
async def get_latest_project_risk(
    project_id: str,
    user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, user, db)
    doc = await db.project_risk_assessments.find_one(
        {"project_id": project_id},
        {"_id": 0},
        sort=[("created_at", -1)],
    )
    if not doc:
        return None
    return ProjectRiskAssessmentOut(**doc)


@router.post("/api/projects/{project_id}/risks/analyze", response_model=ProjectRiskAssessmentOut)
async def analyze_project_risk(
    project_id: str,
    payload: Optional[RiskAnalyzeRequest] = None,
    user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, user, db)
    use_ai = payload.use_ai_explanation if payload is not None else True

    assessment = await generate_risk_assessment(
        db,
        project=project,
        current_user=user,
        use_ai_explanation=use_ai,
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=user["id"],
        actor_name=user["name"],
        actor_role=user["role"],
        action="risk_assessed",
        summary=f"Analyzed project risk: {assessment['overall_score']}/100 ({assessment['risk_category']}).",
        metadata={
            "assessment_id": assessment["id"],
            "overall_score": assessment["overall_score"],
            "risk_category": assessment["risk_category"],
            "ai_mode": assessment["ai_mode"],
        },
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="risk_updated",
        actor=user,
        title=f"Risk Assessment Updated: {assessment['risk_category']}",
        message=f"{user['name']} ran Project Failure Risk Analysis ({assessment['overall_score']}/100).",
        link=f"/projects/{project_id}/risks",
        data={
            "assessment_id": assessment["id"],
            "overall_score": assessment["overall_score"],
            "risk_category": assessment["risk_category"],
        },
    )

    return ProjectRiskAssessmentOut(**assessment)


@router.patch("/api/projects/{project_id}/risks/actions/{risk_key}")
async def update_risk_action_status(
    project_id: str,
    risk_key: str,
    payload: RiskActionUpdateRequest,
    user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, user, db, require_freelancer_owner=True)
    clean_key = (risk_key or "").strip()
    if not clean_key:
        raise HTTPException(status_code=400, detail="Risk key is required.")

    latest = await db.project_risk_assessments.find_one(
        {"project_id": project_id},
        {"_id": 0},
        sort=[("created_at", -1)],
    )
    if not latest:
        raise HTTPException(
            status_code=404,
            detail="Run a project risk assessment before updating risk action statuses.",
        )

    matched_factor = next((rf for rf in (latest.get("risk_factors") or []) if rf.get("risk_key") == clean_key), None)
    if not matched_factor:
        raise HTTPException(status_code=404, detail=f"Risk factor '{clean_key}' not found in the latest assessment.")

    now = _now_iso()
    note = (payload.resolution_note or "").strip()
    if payload.status == "resolved" and not note:
        raise HTTPException(
            status_code=400,
            detail="Please provide a brief resolution note explaining the mitigation applied.",
        )

    action_doc = {
        "id": new_id(),
        "project_id": project_id,
        "risk_key": clean_key,
        "status": payload.status,
        "resolution_note": note,
        "updated_by_id": user["id"],
        "updated_by_name": user["name"],
        "updated_at": now,
    }
    await db.project_risk_actions.update_one(
        {"project_id": project_id, "risk_key": clean_key},
        {"$set": action_doc},
        upsert=True,
    )

    # Recalculate deterministically without extra AI API calls so history reflects mitigation
    updated_assessment = await generate_risk_assessment(
        db,
        project=project,
        current_user=user,
        use_ai_explanation=False,
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=user["id"],
        actor_name=user["name"],
        actor_role=user["role"],
        action="risk_action_updated",
        summary=f"Marked risk '{matched_factor.get('title', clean_key)}' as {payload.status.replace('_', ' ')}.",
        metadata={
            "risk_key": clean_key,
            "status": payload.status,
            "resolution_note": note,
            "updated_score": updated_assessment["overall_score"],
        },
    )

    client_user_id = await resolve_client_user_id(db, project)
    if client_user_id and payload.status in ("in_progress", "resolved"):
        await create_notification(
            db,
            user_id=client_user_id,
            project_id=project_id,
            notif_type="risk_action_updated",
            title=f"Project Risk Action: {payload.status.replace('_', ' ').title()}",
            message=f"{user['name']} marked '{matched_factor.get('title', clean_key)}' as {payload.status.replace('_', ' ')}.",
            link=f"/projects/{project_id}/risks",
        )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="risk_updated",
        actor=user,
        title=f"Risk Mitigation Updated",
        message=f"'{matched_factor.get('title', clean_key)}' marked {payload.status.replace('_', ' ')}.",
        link=f"/projects/{project_id}/risks",
        data={
            "risk_key": clean_key,
            "status": payload.status,
            "overall_score": updated_assessment["overall_score"],
            "risk_category": updated_assessment["risk_category"],
        },
    )

    return {
        "action": action_doc,
        "assessment": ProjectRiskAssessmentOut(**updated_assessment),
    }
