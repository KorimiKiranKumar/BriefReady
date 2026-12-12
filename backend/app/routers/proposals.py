from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.proposal import (
    ProposalCreate,
    ProposalDecisionRequest,
    ProposalOut,
    ProposalUpdate,
    ScopeImpactAnalysis,
)
from ..services.audit_service import create_notification, record_activity, resolve_client_user_id
from ..services.auth_service import new_id, utc_now_iso
from ..services.risk_service import trigger_deterministic_risk_refresh
from ..services.scope_service import apply_approved_proposal_to_scope, calculate_scope_impact
from ..services.ws_manager import ws_manager

router = APIRouter(tags=["Feature Proposals & Client Portal"])


def _enrich_proposal(project: Dict[str, Any], proposal: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(proposal)
    out.pop("_id", None)
    out["project_name"] = project.get("name", "")
    out["impact_analysis"] = calculate_scope_impact(project, proposal)
    return out


@router.get("/api/proposals", response_model=List[ProposalOut])
async def list_all_accessible_proposals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    if current_user["role"] == "freelancer":
        proj_query: Dict[str, Any] = {"freelancer_id": current_user["id"]}
    else:
        email = current_user["email"].lower()
        proj_query = {"$or": [{"client_id": current_user["id"]}, {"client_email": email}]}

    projects = await db.projects.find(proj_query, {"_id": 0}).to_list(length=500)
    proj_map = {p["id"]: p for p in projects}
    if not proj_map:
        return []

    prop_query: Dict[str, Any] = {"project_id": {"$in": list(proj_map.keys())}}
    if current_user["role"] == "client":
        prop_query["status"] = {"$ne": "draft"}
    if status_filter:
        if current_user["role"] == "client" and status_filter == "draft":
            return []
        prop_query["status"] = status_filter

    docs = await db.feature_proposals.find(prop_query, {"_id": 0}).sort("updated_at", -1).to_list(length=500)
    return [_enrich_proposal(proj_map[d["project_id"]], d) for d in docs if d["project_id"] in proj_map]


@router.get("/api/projects/{project_id}/proposals", response_model=List[ProposalOut])
async def list_project_proposals(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    query: Dict[str, Any] = {"project_id": project_id}
    if current_user["role"] == "client":
        query["status"] = {"$ne": "draft"}
    docs = await db.feature_proposals.find(query, {"_id": 0}).sort("created_at", -1).to_list(length=200)
    return [_enrich_proposal(project, d) for d in docs]


@router.post("/api/projects/{project_id}/proposals", response_model=ProposalOut, status_code=status.HTTP_201_CREATED)
async def create_proposal(
    project_id: str,
    payload: ProposalCreate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    now = utc_now_iso()
    initial_status = "pending_approval" if payload.submit_immediately else "draft"

    doc = {
        "id": new_id(),
        "project_id": project_id,
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "reason": payload.reason.strip(),
        "client_benefits": payload.client_benefits.strip(),
        "estimated_days": int(payload.estimated_days),
        "estimated_cost": float(payload.estimated_cost),
        "additional_deliverables": [d.model_dump() for d in payload.additional_deliverables],
        "supporting_notes": payload.supporting_notes.strip(),
        "status": initial_status,
        "proposed_by_id": current_user["id"],
        "proposed_by_name": current_user["name"],
        "decided_by_id": None,
        "decided_by_name": None,
        "decided_at": None,
        "client_comments": "",
        "ai_suggestion_origin": payload.ai_suggestion_origin,
        "created_at": now,
        "updated_at": now,
    }
    await db.feature_proposals.insert_one(dict(doc))

    currency = project.get("currency", "₹")
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="proposal_created",
        summary=f"Created feature proposal '{doc['title']}' (+{doc['estimated_days']} days, +{currency}{doc['estimated_cost']:,.0f})",
        metadata={"proposal_id": doc["id"]},
    )

    if payload.submit_immediately:
        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=current_user["id"],
            actor_name=current_user["name"],
            actor_role="freelancer",
            action="proposal_submitted",
            summary=f"Submitted proposal '{doc['title']}' to client for approval",
            metadata={"proposal_id": doc["id"]},
        )
        client_uid = await resolve_client_user_id(db, project)
        await create_notification(
            db,
            user_id=client_uid,
            project_id=project_id,
            notif_type="new_proposal",
            title=f"New Feature Proposal: {doc['title']}",
            message=f"{current_user['name']} proposed '{doc['title']}' (+{currency}{doc['estimated_cost']:,.0f}, +{doc['estimated_days']} days) on {project['name']}.",
            link=f"/projects/{project_id}/portal",
        )
        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="proposal_submitted",
            actor=current_user,
            title=f"New Feature Proposal: {doc['title']}",
            message=f"{current_user['name']} submitted '{doc['title']}' for client review.",
            link=f"/projects/{project_id}/portal",
            data={"proposal_id": doc["id"]},
        )

    return _enrich_proposal(project, doc)


@router.put("/api/projects/{project_id}/proposals/{proposal_id}", response_model=ProposalOut)
async def update_proposal(
    project_id: str,
    proposal_id: str,
    payload: ProposalUpdate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    proposal = await db.feature_proposals.find_one({"id": proposal_id, "project_id": project_id}, {"_id": 0})
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposal not found.")

    if proposal["status"] not in ("draft", "modification_requested"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot edit proposal while status is '{proposal['status']}'.",
        )

    updates: Dict[str, Any] = {}
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.description is not None:
        updates["description"] = payload.description.strip()
    if payload.reason is not None:
        updates["reason"] = payload.reason.strip()
    if payload.client_benefits is not None:
        updates["client_benefits"] = payload.client_benefits.strip()
    if payload.estimated_days is not None:
        updates["estimated_days"] = int(payload.estimated_days)
    if payload.estimated_cost is not None:
        updates["estimated_cost"] = float(payload.estimated_cost)
    if payload.additional_deliverables is not None:
        updates["additional_deliverables"] = [d.model_dump() for d in payload.additional_deliverables]
    if payload.supporting_notes is not None:
        updates["supporting_notes"] = payload.supporting_notes.strip()

    if updates:
        updates["updated_at"] = utc_now_iso()
        await db.feature_proposals.update_one({"id": proposal_id}, {"$set": updates})

    updated = await db.feature_proposals.find_one({"id": proposal_id}, {"_id": 0})
    return _enrich_proposal(project, updated)


@router.post("/api/projects/{project_id}/proposals/{proposal_id}/submit", response_model=ProposalOut)
async def submit_proposal(
    project_id: str,
    proposal_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    proposal = await db.feature_proposals.find_one({"id": proposal_id, "project_id": project_id}, {"_id": 0})
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposal not found.")

    if proposal["status"] not in ("draft", "modification_requested"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only draft or modification-requested proposals can be submitted (current: '{proposal['status']}').",
        )

    now = utc_now_iso()
    await db.feature_proposals.update_one(
        {"id": proposal_id},
        {"$set": {"status": "pending_approval", "updated_at": now}},
    )

    currency = project.get("currency", "₹")
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="proposal_submitted",
        summary=f"Submitted proposal '{proposal['title']}' to client for approval",
        metadata={"proposal_id": proposal_id},
    )

    client_uid = await resolve_client_user_id(db, project)
    await create_notification(
        db,
        user_id=client_uid,
        project_id=project_id,
        notif_type="new_proposal",
        title=f"Proposal Ready for Review: {proposal['title']}",
        message=f"{current_user['name']} submitted '{proposal['title']}' (+{currency}{proposal['estimated_cost']:,.0f}, +{proposal['estimated_days']} days) on {project['name']}.",
        link=f"/projects/{project_id}/portal",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="proposal_submitted",
        actor=current_user,
        title=f"Proposal Submitted: {proposal['title']}",
        message=f"{current_user['name']} submitted '{proposal['title']}' on {project['name']}.",
        link=f"/projects/{project_id}/portal",
        data={"proposal_id": proposal_id},
    )

    updated = await db.feature_proposals.find_one({"id": proposal_id}, {"_id": 0})
    return _enrich_proposal(project, updated)


@router.post("/api/projects/{project_id}/proposals/{proposal_id}/decide", response_model=ProposalOut)
async def decide_proposal(
    project_id: str,
    proposal_id: str,
    payload: ProposalDecisionRequest,
    current_user: Dict[str, Any] = Depends(require_role("client")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    proposal = await db.feature_proposals.find_one({"id": proposal_id, "project_id": project_id}, {"_id": 0})
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposal not found.")

    if proposal["status"] != "pending_approval":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only pending proposals can be decided (current status: '{proposal['status']}').",
        )

    comments = payload.comments.strip()
    if payload.decision == "modification_requested" and not comments:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide comments explaining the requested modifications.",
        )

    now = utc_now_iso()

    if payload.decision == "approved":
        if project.get("initial_scope_status") != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please confirm the Initial Project Scope (Version 1) before approving additional feature proposals.",
            )
        # Atomically claim pending_approval -> approved to prevent duplicate budget/version updates
        claimed = await db.feature_proposals.find_one_and_update(
            {"id": proposal_id, "project_id": project_id, "status": "pending_approval"},
            {
                "$set": {
                    "status": "approved",
                    "decided_by_id": current_user["id"],
                    "decided_by_name": current_user["name"],
                    "decided_at": now,
                    "client_comments": comments,
                    "updated_at": now,
                }
            },
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )
        if not claimed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This proposal has already been decided and cannot be approved twice.",
            )
        await apply_approved_proposal_to_scope(
            db,
            project=project,
            proposal=claimed,
            client_user=current_user,
            comments=comments,
        )
    elif payload.decision == "rejected":
        await db.feature_proposals.update_one(
            {"id": proposal_id},
            {
                "$set": {
                    "status": "rejected",
                    "decided_by_id": current_user["id"],
                    "decided_by_name": current_user["name"],
                    "decided_at": now,
                    "client_comments": comments,
                    "updated_at": now,
                }
            },
        )
        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=current_user["id"],
            actor_name=current_user["name"],
            actor_role="client",
            action="client_rejected",
            summary=f"Rejected proposal '{proposal['title']}' (official scope unchanged)",
            metadata={"proposal_id": proposal_id, "comments": comments},
        )
        await create_notification(
            db,
            user_id=project["freelancer_id"],
            project_id=project_id,
            notif_type="proposal_rejected",
            title=f"Proposal Rejected: {proposal['title']}",
            message=f"{current_user['name']} rejected '{proposal['title']}' on {project['name']}. Official scope remains unchanged.",
            link=f"/projects/{project_id}/proposals",
        )
        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="proposal_rejected",
            actor=current_user,
            title=f"Proposal Rejected: {proposal['title']}",
            message=f"{current_user['name']} rejected '{proposal['title']}'. Scope unchanged.",
            link=f"/projects/{project_id}/proposals",
            data={"proposal_id": proposal_id},
        )
    else:
        await db.feature_proposals.update_one(
            {"id": proposal_id},
            {
                "$set": {
                    "status": "modification_requested",
                    "decided_by_id": current_user["id"],
                    "decided_by_name": current_user["name"],
                    "decided_at": now,
                    "client_comments": comments,
                    "updated_at": now,
                }
            },
        )
        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=current_user["id"],
            actor_name=current_user["name"],
            actor_role="client",
            action="modification_requested",
            summary=f"Requested modifications on '{proposal['title']}': {comments}",
            metadata={"proposal_id": proposal_id, "comments": comments},
        )
        await create_notification(
            db,
            user_id=project["freelancer_id"],
            project_id=project_id,
            notif_type="modification_requested",
            title=f"Modification Requested: {proposal['title']}",
            message=f"{current_user['name']} requested changes on '{proposal['title']}': {comments}",
            link=f"/projects/{project_id}/proposals",
        )
        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="proposal_modification_requested",
            actor=current_user,
            title=f"Modification Requested: {proposal['title']}",
            message=f"{current_user['name']} requested changes on '{proposal['title']}'.",
            link=f"/projects/{project_id}/proposals",
            data={"proposal_id": proposal_id, "comments": comments},
        )

    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)

    updated_project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    updated_proposal = await db.feature_proposals.find_one({"id": proposal_id}, {"_id": 0})
    return _enrich_proposal(updated_project, updated_proposal)


@router.get("/api/projects/{project_id}/proposals/{proposal_id}/impact", response_model=ScopeImpactAnalysis)
async def get_proposal_impact(
    project_id: str,
    proposal_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    proposal = await db.feature_proposals.find_one({"id": proposal_id, "project_id": project_id}, {"_id": 0})
    if not proposal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proposal not found.")
    if current_user["role"] == "client" and proposal["status"] == "draft":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Draft proposals are not visible to clients.")
    return calculate_scope_impact(project, proposal)
