from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.brief import (
    AISuggestionsResponse,
    GenerateBriefRequest,
    GenerateBriefResponse,
    InitialScopeDecisionRequest,
    ProjectBriefOut,
    SaveBriefRequest,
)
from ..services.ai_service import generate_ai_suggestions, generate_project_brief
from ..services.audit_service import create_notification, record_activity, resolve_client_user_id
from ..services.auth_service import new_id, utc_now_iso
from ..services.risk_service import trigger_deterministic_risk_refresh
from ..services.ws_manager import ws_manager

router = APIRouter(prefix="/api/projects/{project_id}/brief", tags=["AI Brief & Initial Scope"])


@router.get("", response_model=ProjectBriefOut)
async def get_project_brief(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, current_user, db)
    brief = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    if not brief:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved project brief exists yet for this project.",
        )
    return brief


@router.post("/generate", response_model=GenerateBriefResponse)
async def generate_brief(
    project_id: str,
    payload: GenerateBriefRequest,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    source_request = None
    if project.get("request_id"):
        source_request = await db.project_requests.find_one(
            {"id": project["request_id"]}, {"_id": 0, "attachments.data_base64": 0}
        )

    result = await generate_project_brief(
        payload.raw_client_request.strip(),
        project=project,
        source_request=source_request,
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="brief_generated",
        summary=f"Generated AI project brief ({result['ai_mode']})",
        metadata={"ai_mode": result["ai_mode"], "ai_model": result["ai_model"]},
    )
    return result


@router.put("", response_model=ProjectBriefOut)
async def save_project_brief(
    project_id: str,
    payload: SaveBriefRequest,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    now = utc_now_iso()
    brief_dict = payload.brief.model_dump()
    existing = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})

    if not existing:
        brief_doc = {
            "id": new_id(),
            "project_id": project_id,
            "raw_client_request": payload.raw_client_request.strip(),
            "ai_mode": payload.ai_mode,
            "ai_model": payload.ai_model,
            "original_snapshot": brief_dict,
            "current_brief": brief_dict,
            "created_by": current_user["id"],
            "created_at": now,
            "updated_at": now,
        }
        await db.project_briefs.insert_one(dict(brief_doc))

        # Populate confirmed Deliverables collection (Status starts at 'pending')
        deliv_docs = []
        for item in brief_dict.get("deliverables_checklist", []):
            deliv_docs.append(
                {
                    "id": new_id(),
                    "project_id": project_id,
                    "title": item["title"],
                    "description": item.get("description", ""),
                    "category": item.get("category", "Core"),
                    "status": "pending",
                    "is_completed": False,
                    "source": "initial_brief",
                    "proposal_id": None,
                    "version_added": 1,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        if deliv_docs:
            await db.deliverables.insert_many(deliv_docs)

        # Do NOT create Version 1 until Client approves the Initial Scope!
        await db.projects.update_one(
            {"id": project_id},
            {"$set": {"updated_at": now}},
        )

        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=current_user["id"],
            actor_name=current_user["name"],
            actor_role="freelancer",
            action="brief_edited",
            summary="Saved draft project brief to workspace (awaiting client initial scope approval)",
        )
        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="brief_saved",
            actor=current_user,
            title=f"Project Brief Saved: {project['name']}",
            message=f"{current_user['name']} saved the project brief workspace.",
            link=f"/projects/{project_id}/brief",
        )
        return brief_doc

    # Update existing brief; lock original_snapshot once client approves initial scope
    preserved_approved = existing.get("current_brief", {}).get("approved_features", [])
    if preserved_approved and not brief_dict.get("approved_features"):
        brief_dict["approved_features"] = preserved_approved

    update_fields: Dict[str, Any] = {
        "raw_client_request": payload.raw_client_request.strip(),
        "current_brief": brief_dict,
        "updated_at": now,
    }
    if project.get("initial_scope_status") != "approved":
        update_fields["original_snapshot"] = brief_dict

    await db.project_briefs.update_one({"project_id": project_id}, {"$set": update_fields})

    # Sync any newly added checklist items into deliverables collection
    existing_delivs = await db.deliverables.find({"project_id": project_id}, {"title": 1}).to_list(length=500)
    existing_titles = {d["title"].strip().lower() for d in existing_delivs}
    new_delivs = []
    for item in brief_dict.get("deliverables_checklist", []):
        if item["title"].strip().lower() not in existing_titles:
            new_delivs.append(
                {
                    "id": new_id(),
                    "project_id": project_id,
                    "title": item["title"],
                    "description": item.get("description", ""),
                    "category": item.get("category", "Core"),
                    "status": "pending",
                    "is_completed": False,
                    "source": "manual",
                    "proposal_id": None,
                    "version_added": max(int(project.get("current_version", 0)), 1),
                    "created_at": now,
                    "updated_at": now,
                }
            )
            existing_titles.add(item["title"].strip().lower())
    if new_delivs:
        await db.deliverables.insert_many(new_delivs)

    await db.projects.update_one({"id": project_id}, {"$set": {"updated_at": now}})

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="brief_edited",
        summary="Edited and saved project brief workspace",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="brief_saved",
        actor=current_user,
        title=f"Project Brief Updated: {project['name']}",
        message=f"{current_user['name']} updated the project brief.",
        link=f"/projects/{project_id}/brief",
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)

    return await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})


@router.post("/share-scope")
async def share_initial_scope_for_approval(
    project_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Freelancer shares the finalized brief with the client for Initial Scope Agreement."""
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    if not brief_doc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Save a project brief before sharing initial scope with the client.",
        )

    now = utc_now_iso()
    new_proj_status = project.get("status")
    if new_proj_status in ("brief_pending", "planning"):
        new_proj_status = "scope_review"

    await db.projects.update_one(
        {"id": project_id},
        {
            "$set": {
                "initial_scope_status": "pending_client_approval",
                "status": new_proj_status,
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
        actor_role="freelancer",
        action="initial_scope_shared",
        summary="Shared finalized project brief with client for initial scope confirmation (Version 1 pending)",
    )

    client_uid = await resolve_client_user_id(db, project)
    await create_notification(
        db,
        user_id=client_uid,
        project_id=project_id,
        notif_type="initial_scope_shared",
        title=f"Initial Scope Ready for Approval: {project['name']}",
        message=f"{current_user['name']} finalized the project brief and shared it for your scope confirmation.",
        link=f"/projects/{project_id}/brief",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="initial_scope_shared",
        actor=current_user,
        title=f"Initial Scope Shared: {project['name']}",
        message=f"{current_user['name']} shared the finalized brief for Version 1 approval.",
        link=f"/projects/{project_id}/brief",
    )

    return {"message": "Initial scope shared with client for approval.", "initial_scope_status": "pending_client_approval"}


@router.post("/decide-initial-scope")
async def decide_initial_scope(
    project_id: str,
    payload: InitialScopeDecisionRequest,
    current_user: Dict[str, Any] = Depends(require_role("client")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Client confirms the initial project scope (creating Version 1 & starting development) or requests revisions."""
    project = await get_authorized_project(project_id, current_user, db)
    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    if not brief_doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No project brief found to approve.")

    if project.get("initial_scope_status") == "approved":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Initial scope is already approved.")

    comments = payload.comments.strip()
    if payload.decision == "revision_requested" and not comments:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide comments explaining what needs revision.",
        )

    now = utc_now_iso()

    if payload.decision == "approved":
        current_brief = brief_doc.get("current_brief", {})
        delivs = await db.deliverables.find({"project_id": project_id}, {"_id": 0}).to_list(length=500)
        deliv_titles = [d["title"] for d in delivs]

        # Lock original_snapshot as the client-agreed baseline
        await db.project_briefs.update_one(
            {"project_id": project_id},
            {"$set": {"original_snapshot": current_brief, "updated_at": now}},
        )

        # Create Version 1 ONLY now upon client approval
        v1_snapshot = {
            "confirmed_requirements": list(current_brief.get("confirmed_requirements", [])),
            "deliverables": deliv_titles,
            "approved_features": [],
            "budget": float(project.get("budget", 0)),
            "duration_days": int(project.get("duration_days", 0)),
            "deadline": project.get("deadline", ""),
        }
        await db.scope_versions.update_one(
            {"project_id": project_id, "version_number": 1},
            {
                "$set": {
                    "id": new_id(),
                    "project_id": project_id,
                    "version_number": 1,
                    "version_label": "Version 1",
                    "change_type": "initial_brief",
                    "feature_name": "Initial Approved Project Scope",
                    "proposal_id": None,
                    "freelancer_name": project.get("freelancer_name", ""),
                    "client_name": current_user["name"],
                    "decision_date": now,
                    "budget_before": float(project.get("budget", 0)),
                    "budget_after": float(project.get("budget", 0)),
                    "deadline_before": project.get("deadline", ""),
                    "deadline_after": project.get("deadline", ""),
                    "duration_days_before": int(project.get("duration_days", 0)),
                    "duration_days_after": int(project.get("duration_days", 0)),
                    "previous_scope": v1_snapshot,
                    "updated_scope": v1_snapshot,
                    "comments": comments or "Client approved initial project scope (Version 1).",
                    "created_at": now,
                }
            },
            upsert=True,
        )

        await db.projects.update_one(
            {"id": project_id},
            {
                "$set": {
                    "initial_scope_status": "approved",
                    "initial_scope_comments": comments,
                    "initial_scope_approved_at": now,
                    "status": "active",
                    "current_version": 1,
                    "client_id": current_user["id"],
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
            action="initial_scope_approved",
            summary="Approved initial project scope (saved as Version 1; development active)",
            metadata={"comments": comments, "version_label": "Version 1"},
        )

        await create_notification(
            db,
            user_id=project["freelancer_id"],
            project_id=project_id,
            notif_type="initial_scope_approved",
            title=f"Initial Scope Confirmed: {project['name']}",
            message=f"{current_user['name']} approved the initial project scope (Version 1). Development can proceed!",
            link=f"/projects/{project_id}",
        )
        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="initial_scope_approved",
            actor=current_user,
            title=f"Initial Scope Locked (Version 1)",
            message=f"{current_user['name']} confirmed Version 1 scope for {project['name']}.",
            link=f"/projects/{project_id}",
            data={"current_version": 1, "initial_scope_status": "approved"},
        )
        await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)
        return {"initial_scope_status": "approved", "project_status": "active", "current_version": 1}

    # revision_requested
    await db.projects.update_one(
        {"id": project_id},
        {
            "$set": {
                "initial_scope_status": "revision_requested",
                "initial_scope_comments": comments,
                "status": "brief_pending",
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
        action="initial_scope_revision_requested",
        summary=f"Requested brief revision before initial scope sign-off: {comments}",
        metadata={"comments": comments},
    )

    await create_notification(
        db,
        user_id=project["freelancer_id"],
        project_id=project_id,
        notif_type="initial_scope_revision_requested",
        title=f"Brief Revision Requested: {project['name']}",
        message=f"{current_user['name']} requested revisions: {comments}",
        link=f"/projects/{project_id}/brief",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="initial_scope_revision_requested",
        actor=current_user,
        title=f"Scope Revision Requested: {project['name']}",
        message=f"{current_user['name']} requested revisions before Version 1 lock.",
        link=f"/projects/{project_id}/brief",
        data={"initial_scope_status": "revision_requested", "comments": comments},
    )

    return {"initial_scope_status": "revision_requested", "project_status": "brief_pending"}


@router.post("/suggestions", response_model=AISuggestionsResponse)
async def get_ai_suggestions(
    project_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    brief_content = (
        brief_doc.get("current_brief", {})
        if brief_doc
        else {"confirmed_requirements": [project.get("description", "")], "missing_information": []}
    )
    return await generate_ai_suggestions(project, brief_content)
