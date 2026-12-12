import base64
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_current_user, require_role
from ..models.project_request import ProjectRequestCreate, ProjectRequestOut, ProjectRequestReject
from ..services.audit_service import create_notification, record_activity
from ..services.auth_service import new_id, utc_now_iso
from ..services.ws_manager import ws_manager

router = APIRouter(prefix="/api/project-requests", tags=["Project Requests"])


def _compute_duration_days(deadline_str: str) -> int:
    try:
        target = datetime.fromisoformat(deadline_str.replace("Z", "+00:00")).date()
        today = datetime.now(timezone.utc).date()
        return max(1, (target - today).days)
    except ValueError:
        return 14


def _strip_attachment_bytes(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    out["attachments"] = [
        {
            "id": a["id"],
            "filename": a["filename"],
            "content_type": a.get("content_type", "application/octet-stream"),
            "size_bytes": a.get("size_bytes", 0),
        }
        for a in (doc.get("attachments") or [])
    ]
    return out


async def _enrich_requests_with_project(
    db: AsyncIOMotorDatabase, docs: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    pids = [d["project_id"] for d in docs if d.get("project_id")]
    proj_map: Dict[str, Dict[str, Any]] = {}
    if pids:
        projs = await db.projects.find(
            {"id": {"$in": pids}}, {"_id": 0, "id": 1, "budget": 1, "deadline": 1}
        ).to_list(length=500)
        proj_map = {p["id"]: p for p in projs}

    out = []
    for d in docs:
        item = _strip_attachment_bytes(d)
        proj = proj_map.get(d.get("project_id"))
        if proj:
            item["current_project_budget"] = proj.get("budget")
            item["current_project_deadline"] = proj.get("deadline")
        out.append(item)
    return out


@router.get("", response_model=List[ProjectRequestOut])
async def list_project_requests(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """List project requests belonging to the current client or sent to the current freelancer."""
    if current_user["role"] == "client":
        query: Dict[str, Any] = {"client_id": current_user["id"]}
    else:
        query = {"freelancer_id": current_user["id"]}

    if status_filter and status_filter != "all":
        query["status"] = status_filter

    docs = await db.project_requests.find(query, {"_id": 0}).sort("created_at", -1).to_list(length=300)
    return await _enrich_requests_with_project(db, docs)


@router.post("", response_model=ProjectRequestOut, status_code=status.HTTP_201_CREATED)
async def create_project_request(
    payload: ProjectRequestCreate,
    current_user: Dict[str, Any] = Depends(require_role("client")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Client submits a formal project request to a specific registered freelancer."""
    freelancer = await db.users.find_one(
        {"id": payload.freelancer_id, "role": "freelancer"}, {"_id": 0, "password_hash": 0}
    )
    if not freelancer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected freelancer account was not found.",
        )
    if bool(freelancer.get("is_demo", False)) != bool(current_user.get("is_demo", False)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo accounts and real accounts are isolated and cannot send cross-mode requests.",
        )

    now = utc_now_iso()
    req_id = new_id()
    duration_days = _compute_duration_days(payload.expected_deadline.strip())

    attachments = []
    for att in payload.attachments[:5]:
        attachments.append(
            {
                "id": new_id(),
                "filename": att.filename.strip(),
                "content_type": att.content_type,
                "size_bytes": att.size_bytes,
                "data_base64": att.data_base64,
            }
        )

    doc = {
        "id": req_id,
        "client_id": current_user["id"],
        "client_name": current_user["name"],
        "client_email": current_user["email"].lower(),
        "client_company": current_user.get("company", ""),
        "freelancer_id": freelancer["id"],
        "freelancer_name": freelancer["name"],
        "freelancer_email": freelancer["email"],
        "project_title": payload.project_title.strip(),
        "project_description": payload.project_description.strip(),
        "detailed_requirements": payload.detailed_requirements.strip(),
        "required_skills": [s.strip() for s in payload.required_skills if s.strip()],
        "expected_deliverables": [d.strip() for d in payload.expected_deliverables if d.strip()],
        "currency": payload.currency.strip() or "₹",
        "budget": float(payload.budget),
        "expected_deadline": payload.expected_deadline.strip()[:10],
        "duration_days": duration_days,
        "attachments": attachments,
        "status": "pending",
        "rejection_reason": "",
        "project_id": None,
        "created_at": now,
        "updated_at": now,
    }
    await db.project_requests.insert_one(dict(doc))

    await create_notification(
        db,
        user_id=freelancer["id"],
        project_id=req_id,
        notif_type="new_project_request",
        title=f"New Project Request: {doc['project_title']}",
        message=f"{current_user['name']} sent you a project request ({doc['currency']}{doc['budget']:,.0f}, due {doc['expected_deadline']}).",
        link="/freelancer/requests",
    )

    await ws_manager.send_request_event(
        target_user_ids={freelancer["id"], current_user["id"]},
        event="project_request_created",
        request_doc=doc,
        actor=current_user,
        title=f"New Project Request: {doc['project_title']}",
        message=f"{current_user['name']} sent a request ({doc['currency']}{doc['budget']:,.0f}).",
        link="/freelancer/requests",
    )

    return _strip_attachment_bytes(doc)


@router.get("/{request_id}", response_model=ProjectRequestOut)
async def get_project_request(
    request_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    doc = await db.project_requests.find_one({"id": request_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project request not found.")
    if current_user["id"] not in (doc["client_id"], doc["freelancer_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this request.")
    return _strip_attachment_bytes(doc)


@router.get("/{request_id}/attachments/{attachment_id}")
async def download_attachment(
    request_id: str,
    attachment_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    doc = await db.project_requests.find_one({"id": request_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project request not found.")
    if current_user["id"] not in (doc["client_id"], doc["freelancer_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized.")

    att = next((a for a in (doc.get("attachments") or []) if a["id"] == attachment_id), None)
    if not att:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")

    raw_b64 = att.get("data_base64", "")
    if "," in raw_b64:
        raw_b64 = raw_b64.split(",", 1)[1]
    content = base64.b64decode(raw_b64) if raw_b64 else b""
    return Response(
        content=content,
        media_type=att.get("content_type", "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{att["filename"]}"'},
    )


@router.post("/{request_id}/accept")
async def accept_project_request(
    request_id: str,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Freelancer accepts a request sent to them, creating an assigned project."""
    req = await db.project_requests.find_one({"id": request_id}, {"_id": 0})
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project request not found.")
    if req["freelancer_id"] != current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requested freelancer can accept this request.",
        )
    if req["status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Request has already been {req['status']}.",
        )

    now = utc_now_iso()
    project_id = new_id()
    project_doc = {
        "id": project_id,
        "request_id": req["id"],
        "name": req["project_title"],
        "client_name": req["client_name"],
        "client_email": req["client_email"],
        "client_id": req["client_id"],
        "freelancer_id": current_user["id"],
        "freelancer_name": current_user["name"],
        "description": req["project_description"],
        "required_skills": req.get("required_skills", []),
        "currency": req.get("currency", "₹"),
        "original_budget": float(req["budget"]),
        "budget": float(req["budget"]),
        "original_duration_days": int(req["duration_days"]),
        "duration_days": int(req["duration_days"]),
        "original_deadline": req["expected_deadline"],
        "deadline": req["expected_deadline"],
        "status": "brief_pending",
        "initial_scope_status": "not_shared",
        "initial_scope_comments": "",
        "initial_scope_approved_at": None,
        "current_version": 0,
        "created_at": now,
        "updated_at": now,
    }
    await db.projects.insert_one(dict(project_doc))

    await db.project_requests.update_one(
        {"id": request_id},
        {"$set": {"status": "accepted", "project_id": project_id, "updated_at": now}},
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project_doc["name"],
        actor_id=req["client_id"],
        actor_name=req["client_name"],
        actor_role="client",
        action="request_submitted",
        summary=f"Submitted project request '{req['project_title']}' to {current_user['name']}",
        metadata={"request_id": req["id"], "budget": req["budget"], "deadline": req["expected_deadline"]},
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project_doc["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="request_accepted",
        summary=f"Accepted project request and assigned project '{project_doc['name']}'",
        metadata={"request_id": req["id"]},
    )

    await create_notification(
        db,
        user_id=req["client_id"],
        project_id=project_id,
        notif_type="request_accepted",
        title=f"Request Accepted: {project_doc['name']}",
        message=f"{current_user['name']} accepted your project request. AI Brief preparation has begun.",
        link=f"/projects/{project_id}",
    )

    updated_req = await db.project_requests.find_one({"id": request_id}, {"_id": 0})
    await ws_manager.send_request_event(
        target_user_ids={req["client_id"], current_user["id"]},
        event="project_request_accepted",
        request_doc=updated_req,
        actor=current_user,
        title=f"Request Accepted: {project_doc['name']}",
        message=f"{current_user['name']} accepted '{project_doc['name']}'.",
        link=f"/projects/{project_id}",
    )
    return {
        "request": _strip_attachment_bytes(updated_req),
        "project": {k: v for k, v in project_doc.items() if k != "_id"},
    }


@router.post("/{request_id}/reject", response_model=ProjectRequestOut)
async def reject_project_request(
    request_id: str,
    payload: ProjectRequestReject,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Freelancer rejects a request sent to them; no project is created."""
    req = await db.project_requests.find_one({"id": request_id}, {"_id": 0})
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project request not found.")
    if req["freelancer_id"] != current_user["id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the requested freelancer can reject this request.",
        )
    if req["status"] != "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Request has already been {req['status']}.",
        )

    now = utc_now_iso()
    reason = payload.rejection_reason.strip()
    await db.project_requests.update_one(
        {"id": request_id},
        {"$set": {"status": "rejected", "rejection_reason": reason, "updated_at": now}},
    )

    await create_notification(
        db,
        user_id=req["client_id"],
        project_id=request_id,
        notif_type="request_rejected",
        title=f"Request Declined: {req['project_title']}",
        message=f"{current_user['name']} declined '{req['project_title']}'." + (f" Reason: {reason}" if reason else ""),
        link="/client/requests",
    )

    updated = await db.project_requests.find_one({"id": request_id}, {"_id": 0})
    await ws_manager.send_request_event(
        target_user_ids={req["client_id"], current_user["id"]},
        event="project_request_rejected",
        request_doc=updated,
        actor=current_user,
        title=f"Request Declined: {req['project_title']}",
        message=f"{current_user['name']} declined '{req['project_title']}'.",
        link="/client/requests",
    )
    return _strip_attachment_bytes(updated)
