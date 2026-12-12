from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user, require_role
from ..models.clarification import (
    ClarificationAnswerRequest,
    ClarificationApplyRequest,
    ClarificationBatchCreate,
    ClarificationFollowUpRequest,
    ClarificationOut,
)
from ..services.audit_service import create_notification, record_activity, resolve_client_user_id
from ..services.auth_service import new_id, normalize_role, utc_now_iso
from ..services.risk_service import trigger_deterministic_risk_refresh
from ..services.ws_manager import ws_manager

router = APIRouter(tags=["Clarification Questions"])


def _access_query(user: Dict[str, Any]) -> Dict[str, Any]:
    if normalize_role(user.get("role")) == "freelancer":
        return {"freelancer_id": user["id"]}
    email = user["email"].strip().lower()
    return {"$or": [{"client_id": user["id"]}, {"client_email": email}]}


def _normalize_clarification(doc: Dict[str, Any], project_name: str = "") -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    if project_name:
        out["project_name"] = project_name
    out.setdefault("client_clarification_request", "")
    out.setdefault("thread", [])
    return out


@router.get("/api/clarifications", response_model=List[ClarificationOut])
async def list_all_clarifications(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    projects = await db.projects.find(_access_query(current_user), {"_id": 0, "id": 1, "name": 1}).to_list(length=500)
    proj_map = {p["id"]: p["name"] for p in projects}
    if not proj_map:
        return []
    docs = (
        await db.clarifications.find({"project_id": {"$in": list(proj_map.keys())}}, {"_id": 0})
        .sort("created_at", -1)
        .to_list(length=500)
    )
    return [_normalize_clarification(d, proj_map.get(d["project_id"], "")) for d in docs]


@router.get("/api/projects/{project_id}/clarifications", response_model=List[ClarificationOut])
async def list_project_clarifications(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    docs = (
        await db.clarifications.find({"project_id": project_id}, {"_id": 0})
        .sort("created_at", 1)
        .to_list(length=200)
    )
    return [_normalize_clarification(d, project["name"]) for d in docs]


@router.post("/api/projects/{project_id}/clarifications", response_model=List[ClarificationOut], status_code=status.HTTP_201_CREATED)
async def create_clarifications(
    project_id: str,
    payload: ClarificationBatchCreate,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    now = utc_now_iso()

    docs = []
    for item in payload.questions:
        q_text = item.question.strip()
        if not q_text:
            continue
        docs.append(
            {
                "id": new_id(),
                "project_id": project_id,
                "project_name": project["name"],
                "question": q_text,
                "context": item.context.strip(),
                "answer": "",
                "client_clarification_request": "",
                "thread": [
                    {
                        "sender_role": "freelancer",
                        "sender_name": current_user["name"],
                        "message": q_text,
                        "created_at": now,
                    }
                ],
                "status": "pending",
                "asked_by_id": current_user["id"],
                "asked_by_name": current_user["name"],
                "answered_by_id": None,
                "answered_by_name": None,
                "answered_at": None,
                "applied_at": None,
                "created_at": now,
                "updated_at": now,
            }
        )

    if not docs:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="At least one non-empty question is required.")

    await db.clarifications.insert_many([dict(d) for d in docs])

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="clarification_asked",
        summary=f"Sent {len(docs)} clarification question(s) to client",
        metadata={"count": len(docs)},
    )

    client_uid = await resolve_client_user_id(db, project)
    await create_notification(
        db,
        user_id=client_uid,
        project_id=project_id,
        notif_type="clarification_asked",
        title=f"Clarification Questions: {project['name']}",
        message=f"{current_user['name']} sent {len(docs)} question(s) to clarify project requirements.",
        link=f"/projects/{project_id}/clarifications",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="clarification_asked",
        actor=current_user,
        title=f"New Clarification Questions ({len(docs)})",
        message=f"{current_user['name']} sent {len(docs)} question(s) on {project['name']}.",
        link=f"/projects/{project_id}/clarifications",
        data={"count": len(docs)},
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)

    return docs


@router.post("/api/projects/{project_id}/clarifications/{clarification_id}/answer", response_model=ClarificationOut)
async def answer_clarification(
    project_id: str,
    clarification_id: str,
    payload: ClarificationAnswerRequest,
    current_user: Dict[str, Any] = Depends(require_role("client")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    doc = await db.clarifications.find_one({"id": clarification_id, "project_id": project_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clarification question not found.")

    now = utc_now_iso()
    answer_text = payload.answer.strip()
    thread = list(doc.get("thread") or [])
    thread.append(
        {
            "sender_role": "client",
            "sender_name": current_user["name"],
            "message": answer_text,
            "created_at": now,
        }
    )

    await db.clarifications.update_one(
        {"id": clarification_id},
        {
            "$set": {
                "answer": answer_text,
                "thread": thread,
                "status": "answered",
                "answered_by_id": current_user["id"],
                "answered_by_name": current_user["name"],
                "answered_at": now,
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
        action="clarification_answered",
        summary=f"Answered clarification: '{doc['question'][:80]}'",
        metadata={"clarification_id": clarification_id},
    )

    await create_notification(
        db,
        user_id=project["freelancer_id"],
        project_id=project_id,
        notif_type="clarification_answered",
        title=f"Client Answered Clarification: {project['name']}",
        message=f"{current_user['name']} answered: {answer_text[:100]}",
        link=f"/projects/{project_id}/clarifications",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="clarification_answered",
        actor=current_user,
        title=f"Clarification Answered: {project['name']}",
        message=f"{current_user['name']} answered: {answer_text[:100]}",
        link=f"/projects/{project_id}/clarifications",
        data={"clarification_id": clarification_id},
    )
    await trigger_deterministic_risk_refresh(db, project_id=project_id, current_user=current_user)

    updated = await db.clarifications.find_one({"id": clarification_id}, {"_id": 0})
    return _normalize_clarification(updated, project["name"])


@router.post("/api/projects/{project_id}/clarifications/{clarification_id}/request-clarification", response_model=ClarificationOut)
async def client_request_further_clarification(
    project_id: str,
    clarification_id: str,
    payload: ClarificationFollowUpRequest,
    current_user: Dict[str, Any] = Depends(require_role("client")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Client asks the freelancer to clarify or rephrase a question before answering."""
    project = await get_authorized_project(project_id, current_user, db)
    doc = await db.clarifications.find_one({"id": clarification_id, "project_id": project_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clarification question not found.")

    now = utc_now_iso()
    msg = payload.message.strip()
    thread = list(doc.get("thread") or [])
    thread.append(
        {
            "sender_role": "client",
            "sender_name": current_user["name"],
            "message": f"[Requested Clarification] {msg}",
            "created_at": now,
        }
    )

    await db.clarifications.update_one(
        {"id": clarification_id},
        {
            "$set": {
                "client_clarification_request": msg,
                "thread": thread,
                "status": "needs_freelancer_clarification",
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
        action="clarification_asked",
        summary=f"Client requested further clarification on question: '{msg[:80]}'",
        metadata={"clarification_id": clarification_id},
    )

    await create_notification(
        db,
        user_id=project["freelancer_id"],
        project_id=project_id,
        notif_type="clarification_asked",
        title=f"Client Needs Clarification: {project['name']}",
        message=f"{current_user['name']}: {msg[:100]}",
        link=f"/projects/{project_id}/clarifications",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="clarification_requested",
        actor=current_user,
        title=f"Client Needs Clarification: {project['name']}",
        message=f"{current_user['name']}: {msg[:100]}",
        link=f"/projects/{project_id}/clarifications",
        data={"clarification_id": clarification_id},
    )

    updated = await db.clarifications.find_one({"id": clarification_id}, {"_id": 0})
    return _normalize_clarification(updated, project["name"])


@router.post("/api/projects/{project_id}/clarifications/{clarification_id}/follow-up", response_model=ClarificationOut)
async def freelancer_follow_up_clarification(
    project_id: str,
    clarification_id: str,
    payload: ClarificationFollowUpRequest,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Freelancer provides further explanation or asks an additional follow-up question."""
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    doc = await db.clarifications.find_one({"id": clarification_id, "project_id": project_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clarification question not found.")

    now = utc_now_iso()
    msg = payload.message.strip()
    thread = list(doc.get("thread") or [])
    thread.append(
        {
            "sender_role": "freelancer",
            "sender_name": current_user["name"],
            "message": msg,
            "created_at": now,
        }
    )

    await db.clarifications.update_one(
        {"id": clarification_id},
        {
            "$set": {
                "thread": thread,
                "status": "pending",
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
        action="clarification_asked",
        summary=f"Sent follow-up clarification to client: '{msg[:80]}'",
        metadata={"clarification_id": clarification_id},
    )

    client_uid = await resolve_client_user_id(db, project)
    await create_notification(
        db,
        user_id=client_uid,
        project_id=project_id,
        notif_type="clarification_asked",
        title=f"Follow-Up Clarification: {project['name']}",
        message=f"{current_user['name']}: {msg[:100]}",
        link=f"/projects/{project_id}/clarifications",
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="clarification_follow_up",
        actor=current_user,
        title=f"Follow-Up Clarification: {project['name']}",
        message=f"{current_user['name']}: {msg[:100]}",
        link=f"/projects/{project_id}/clarifications",
        data={"clarification_id": clarification_id},
    )

    updated = await db.clarifications.find_one({"id": clarification_id}, {"_id": 0})
    return _normalize_clarification(updated, project["name"])


@router.post("/api/projects/{project_id}/clarifications/{clarification_id}/apply", response_model=ClarificationOut)
async def apply_clarification_to_brief(
    project_id: str,
    clarification_id: str,
    payload: ClarificationApplyRequest,
    current_user: Dict[str, Any] = Depends(require_role("freelancer")),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Add client-clarified requirement into the current project brief without altering raw_client_request."""
    project = await get_authorized_project(project_id, current_user, db, require_freelancer_owner=True)
    doc = await db.clarifications.find_one({"id": clarification_id, "project_id": project_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clarification question not found.")
    if not doc.get("answer"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot apply to brief before the client submits an answer.",
        )

    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    if not brief_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generate and save a project brief before applying clarifications.",
        )

    now = utc_now_iso()
    req_entry = f"[Clarified] {payload.clarified_requirement.strip()}"
    curr_brief = dict(brief_doc.get("current_brief", {}))
    confirmed = list(curr_brief.get("confirmed_requirements", []))
    if req_entry not in confirmed:
        confirmed.append(req_entry)
    curr_brief["confirmed_requirements"] = confirmed

    await db.project_briefs.update_one(
        {"project_id": project_id},
        {"$set": {"current_brief": curr_brief, "updated_at": now}},
    )

    await db.clarifications.update_one(
        {"id": clarification_id},
        {"$set": {"status": "applied_to_brief", "applied_at": now, "updated_at": now}},
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role="freelancer",
        action="clarification_applied",
        summary=f"Updated brief with clarified requirement: '{payload.clarified_requirement.strip()[:80]}'",
        metadata={"clarification_id": clarification_id},
    )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="clarification_applied",
        actor=current_user,
        title=f"Brief Updated from Clarification",
        message=f"Added clarified requirement to {project['name']}.",
        link=f"/projects/{project_id}/brief",
        data={"clarification_id": clarification_id},
    )

    updated = await db.clarifications.find_one({"id": clarification_id}, {"_id": 0})
    return _normalize_clarification(updated, project["name"])
