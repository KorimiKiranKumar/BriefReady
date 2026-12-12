from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.project import ProjectCreate, ProjectOut, ProjectUpdate
from ..services.audit_service import record_activity
from ..services.auth_service import new_id, normalize_role, utc_now_iso
from ..services.risk_service import trigger_deterministic_risk_refresh
from ..services.scope_service import add_days_to_date
from ..services.ws_manager import ws_manager

router = APIRouter(prefix="/api/projects", tags=["Projects"])


async def _enrich_project(db: AsyncIOMotorDatabase, project: Dict[str, Any]) -> Dict[str, Any]:
    pid = project["id"]
    has_brief = await db.project_briefs.count_documents({"project_id": pid}) > 0
    deliv_total = await db.deliverables.count_documents({"project_id": pid})
    deliv_done = await db.deliverables.count_documents({"project_id": pid, "is_completed": True})
    pend_props = await db.feature_proposals.count_documents({"project_id": pid, "status": "pending_approval"})
    pend_clar = await db.clarifications.count_documents({"project_id": pid, "status": "pending"})
    return {
        **project,
        "initial_scope_status": project.get("initial_scope_status", "not_shared"),
        "initial_scope_comments": project.get("initial_scope_comments", ""),
        "required_skills": project.get("required_skills", []),
        "has_brief": has_brief,
        "deliverables_total": deliv_total,
        "deliverables_completed": deliv_done,
        "pending_proposals_count": pend_props,
        "pending_clarifications_count": pend_clar,
    }


@router.get("", response_model=List[ProjectOut])
async def list_projects(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    include_archived: bool = Query(default=True),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    if normalize_role(current_user.get("role")) == "freelancer":
        query: Dict[str, Any] = {"freelancer_id": current_user["id"]}
    else:
        email = current_user["email"].lower()
        query = {"$or": [{"client_id": current_user["id"]}, {"client_email": email}]}

    if status_filter and status_filter != "all":
        query["status"] = status_filter
    elif not include_archived:
        query["status"] = {"$ne": "archived"}

    docs = await db.projects.find(query, {"_id": 0}).sort("updated_at", -1).to_list(length=500)
    return [await _enrich_project(db, p) for p in docs]


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    now = utc_now_iso()
    today_str = datetime.now(timezone.utc).date().isoformat()
    deadline_str = payload.deadline.strip() if payload.deadline else add_days_to_date(today_str, payload.duration_days)
    client_email = payload.client_email.strip().lower()

    client_user = await db.users.find_one({"email": client_email, "role": "client"}, {"id": 1})
    client_id = client_user["id"] if client_user else None

    project_doc = {
        "id": new_id(),
        "request_id": None,
        "name": payload.name.strip(),
        "client_name": payload.client_name.strip(),
        "client_email": client_email,
        "client_id": client_id,
        "freelancer_id": current_user["id"],
        "freelancer_name": current_user["name"],
        "description": payload.description.strip(),
        "required_skills": [s.strip() for s in payload.required_skills if s.strip()],
        "currency": payload.currency.strip() or "₹",
        "original_budget": float(payload.budget),
        "budget": float(payload.budget),
        "original_duration_days": int(payload.duration_days),
        "duration_days": int(payload.duration_days),
        "original_deadline": deadline_str,
        "deadline": deadline_str,
        "status": payload.status,
        "initial_scope_status": "not_shared",
        "initial_scope_comments": "",
        "initial_scope_approved_at": None,
        "current_version": 0,
        "created_at": now,
        "updated_at": now,
    }
    await db.projects.insert_one(dict(project_doc))

    await record_activity(
        db,
        project_id=project_doc["id"],
        project_name=project_doc["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="project_created",
        summary=f"Created project '{project_doc['name']}' for {project_doc['client_name']}",
        metadata={"budget": project_doc["budget"], "duration_days": project_doc["duration_days"]},
    )

    return await _enrich_project(db, project_doc)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    return await _enrich_project(db, project)


@router.get("/{project_id}/source-request")
async def get_project_source_request(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Return original client project request (if created via request flow) plus formatted text for AI analysis."""
    project = await get_authorized_project(project_id, current_user, db)
    req_id = project.get("request_id")
    if not req_id:
        return {
            "has_source_request": False,
            "request": None,
            "formatted_text": project.get("description", ""),
        }
    req = await db.project_requests.find_one({"id": req_id}, {"_id": 0})
    if not req:
        return {
            "has_source_request": False,
            "request": None,
            "formatted_text": project.get("description", ""),
        }
    req_clean = dict(req)
    req_clean["attachments"] = [
        {
            "id": a["id"],
            "filename": a["filename"],
            "content_type": a.get("content_type", "application/octet-stream"),
            "size_bytes": a.get("size_bytes", 0),
        }
        for a in (req.get("attachments") or [])
    ]
    deliverables_text = ", ".join(req.get("expected_deliverables") or [])
    parts = [
        req.get("project_description", ""),
        req.get("detailed_requirements", ""),
    ]
    if deliverables_text:
        parts.append(f"Expected deliverables: {deliverables_text}.")

    formatted_text = "\n\n".join(p for p in parts if p and p.strip())
    return {
        "has_source_request": True,
        "request": req_clean,
        "formatted_text": formatted_text,
    }


@router.put("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: str,
    payload: ProjectUpdate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    updates: Dict[str, Any] = {}

    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.description is not None:
        updates["description"] = payload.description.strip()
    if payload.currency is not None:
        updates["currency"] = payload.currency.strip() or "₹"
    if payload.budget is not None:
        updates["budget"] = float(payload.budget)
        if project.get("initial_scope_status") != "approved":
            updates["original_budget"] = float(payload.budget)
    if payload.duration_days is not None:
        updates["duration_days"] = int(payload.duration_days)
        if project.get("initial_scope_status") != "approved":
            updates["original_duration_days"] = int(payload.duration_days)
    if payload.deadline is not None:
        updates["deadline"] = payload.deadline.strip()
        if project.get("initial_scope_status") != "approved":
            updates["original_deadline"] = payload.deadline.strip()
    if payload.status is not None:
        updates["status"] = payload.status

    if updates:
        updates["updated_at"] = utc_now_iso()
        await db.projects.update_one({"id": project_id}, {"$set": updates})

    updated = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if updates:
        evt_name = (
            "budget_updated"
            if "budget" in updates
            else ("deadline_updated" if "deadline" in updates else "project_updated")
        )
        await ws_manager.broadcast_project_event(
            db,
            project=updated,
            event=evt_name,
            actor=current_user,
            title=f"Project Updated: {updated['name']}",
            message=f"{current_user['name']} updated project details on {updated['name']}.",
            link=f"/projects/{project_id}",
            data={
                "budget": updated.get("budget"),
                "deadline": updated.get("deadline"),
                "duration_days": updated.get("duration_days"),
                "status": updated.get("status"),
            },
        )
        await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)
    return await _enrich_project(db, updated)


@router.post("/{project_id}/archive", response_model=ProjectOut)
async def archive_project(
    project_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    new_status = "active" if project.get("status") == "archived" else "archived"
    await db.projects.update_one(
        {"id": project_id},
        {"$set": {"status": new_status, "updated_at": utc_now_iso()}},
    )
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="project_archived",
        summary=f"Changed project status to '{new_status}'",
    )
    updated = await db.projects.find_one({"id": project_id}, {"_id": 0})
    await ws_manager.broadcast_project_event(
        db,
        project=updated,
        event="project_updated",
        actor=current_user,
        title=f"Project Status Changed: {updated['name']}",
        message=f"Project status changed to '{new_status}'.",
        link=f"/projects/{project_id}",
        data={"status": new_status},
    )
    return await _enrich_project(db, updated)


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    await db.projects.delete_one({"id": project_id})
    await db.project_briefs.delete_many({"project_id": project_id})
    await db.clarifications.delete_many({"project_id": project_id})
    await db.deliverables.delete_many({"project_id": project_id})
    await db.feature_proposals.delete_many({"project_id": project_id})
    await db.scope_versions.delete_many({"project_id": project_id})
    await db.project_estimates.delete_many({"project_id": project_id})
    await db.estimation_configs.delete_many({"scope_key": f"project:{project_id}"})
    await db.project_risk_assessments.delete_many({"project_id": project_id})
    await db.project_risk_actions.delete_many({"project_id": project_id})
    await db.risk_configs.delete_many({"scope_key": f"project:{project_id}"})
    await db.project_messages.delete_many({"project_id": project_id})
    await db.project_ideas.delete_many({"project_id": project_id})
    await db.notifications.delete_many({"project_id": project_id})
    await db.activity_logs.delete_many({"project_id": project_id})
    return {"message": "Project and all associated records deleted."}
