from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.deliverable import DeliverableCreate, DeliverableOut, DeliverableUpdate
from ..services.audit_service import record_activity
from ..services.auth_service import new_id, utc_now_iso
from ..services.risk_service import trigger_deterministic_risk_refresh
from ..services.ws_manager import ws_manager

router = APIRouter(prefix="/api/projects/{project_id}/deliverables", tags=["Deliverables"])


def _normalize_deliverable(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    if "status" not in out or not out["status"]:
        out["status"] = "completed" if out.get("is_completed") else "pending"
    out["is_completed"] = out["status"] == "completed"
    return out


@router.get("", response_model=List[DeliverableOut])
async def list_deliverables(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, current_user, db)
    docs = await db.deliverables.find({"project_id": project_id}, {"_id": 0}).sort("created_at", 1).to_list(length=500)
    return [_normalize_deliverable(d) for d in docs]


@router.get("/proposed")
async def list_proposed_unconfirmed_deliverables(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Return unconfirmed deliverables from non-approved feature proposals separately from confirmed deliverables."""
    await get_authorized_project(project_id, current_user, db)
    prop_query: Dict[str, Any] = {
        "project_id": project_id,
        "status": {"$in": ["pending_approval", "modification_requested"] if current_user["role"] == "client" else ["draft", "pending_approval", "modification_requested"]},
    }
    proposals = await db.feature_proposals.find(prop_query, {"_id": 0}).sort("created_at", -1).to_list(length=200)
    items = []
    for p in proposals:
        for d in p.get("additional_deliverables") or []:
            items.append(
                {
                    "proposal_id": p["id"],
                    "proposal_title": p["title"],
                    "proposal_status": p["status"],
                    "title": d.get("title", ""),
                    "description": d.get("description", ""),
                }
            )
    return items


@router.post("", response_model=DeliverableOut, status_code=status.HTTP_201_CREATED)
async def create_deliverable(
    project_id: str,
    payload: DeliverableCreate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    now = utc_now_iso()
    doc = {
        "id": new_id(),
        "project_id": project_id,
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "category": payload.category.strip() or "Core",
        "status": payload.status,
        "is_completed": payload.status == "completed",
        "source": "manual",
        "proposal_id": None,
        "version_added": max(int(project.get("current_version", 0)), 1),
        "created_at": now,
        "updated_at": now,
    }
    await db.deliverables.insert_one(dict(doc))

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="deliverable_updated",
        summary=f"Added deliverable '{doc['title']}'",
    )
    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="deliverable_updated",
        actor=current_user,
        title=f"Deliverable Added: {project['name']}",
        message=f"Added '{doc['title']}' to deliverables.",
        link=f"/projects/{project_id}/brief",
        data={"deliverable_id": doc["id"]},
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)
    return _normalize_deliverable(doc)


@router.patch("/{deliverable_id}", response_model=DeliverableOut)
async def update_deliverable(
    project_id: str,
    deliverable_id: str,
    payload: DeliverableUpdate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    existing = await db.deliverables.find_one({"id": deliverable_id, "project_id": project_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deliverable not found.")

    updates: Dict[str, Any] = {}
    if payload.title is not None:
        updates["title"] = payload.title.strip()
    if payload.description is not None:
        updates["description"] = payload.description.strip()
    if payload.category is not None:
        updates["category"] = payload.category.strip()

    if payload.status is not None:
        updates["status"] = payload.status
        updates["is_completed"] = payload.status == "completed"
    elif payload.is_completed is not None:
        updates["is_completed"] = payload.is_completed
        updates["status"] = "completed" if payload.is_completed else "pending"

    if updates:
        updates["updated_at"] = utc_now_iso()
        await db.deliverables.update_one({"id": deliverable_id}, {"$set": updates})

    updated = _normalize_deliverable(await db.deliverables.find_one({"id": deliverable_id}, {"_id": 0}))
    if payload.status is not None or payload.is_completed is not None:
        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=current_user["id"],
            actor_name=current_user["name"],
            actor_role="freelancer",
            action="deliverable_updated",
            summary=f"Updated deliverable '{updated['title']}' status to {updated['status']}",
        )
    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="deliverable_updated",
        actor=current_user,
        title=f"Deliverable Updated: {project['name']}",
        message=f"'{updated['title']}' is now {updated['status'].replace('_', ' ')}.",
        link=f"/projects/{project_id}/brief",
        data={"deliverable_id": deliverable_id, "status": updated["status"]},
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)
    return updated


@router.delete("/{deliverable_id}")
async def delete_deliverable(
    project_id: str,
    deliverable_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    existing = await db.deliverables.find_one({"id": deliverable_id, "project_id": project_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Deliverable not found.")
    await db.deliverables.delete_one({"id": deliverable_id})
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="deliverable_updated",
        summary=f"Removed deliverable '{existing['title']}'",
    )
    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="deliverable_updated",
        actor=current_user,
        title=f"Deliverable Removed: {project['name']}",
        message=f"Removed '{existing['title']}' from deliverables.",
        link=f"/projects/{project_id}/brief",
        data={"deliverable_id": deliverable_id},
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)
    return {"message": "Deliverable removed."}
