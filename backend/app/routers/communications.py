import base64
import binascii
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_authorized_project, get_current_user
from ..models.communication import (
    ProjectIdeaCreate,
    ProjectIdeaDecisionRequest,
    ProjectIdeaOut,
    ProjectMessageCreate,
    ProjectMessageOut,
    ProjectMessagesThreadOut,
)
from ..services.audit_service import create_notification, record_activity, resolve_client_user_id
from ..services.auth_service import new_id, normalize_role, utc_now_iso
from ..services.ws_manager import ws_manager

router = APIRouter(tags=["Project Messaging & Idea Suggestions"])

BLOCKED_EXTENSIONS = {
    ".exe", ".bat", ".cmd", ".sh", ".ps1", ".vbs", ".js", ".msi", ".dll", ".com", ".scr",
}


def _access_query(user: Dict[str, Any]) -> Dict[str, Any]:
    if normalize_role(user.get("role")) == "freelancer":
        return {"freelancer_id": user["id"]}
    email = (user.get("email") or "").strip().lower()
    return {"$or": [{"client_id": user["id"]}, {"client_email": email}]}


def _strip_message_bytes(doc: Dict[str, Any], current_user_id: str) -> Dict[str, Any]:
    out = dict(doc)
    out.pop("_id", None)
    read_by = list(out.get("read_by") or [])
    out["read_by"] = read_by
    out["is_read_by_me"] = current_user_id in read_by
    out["attachments"] = [
        {
            "id": a["id"],
            "filename": a["filename"],
            "content_type": a.get("content_type", "application/octet-stream"),
            "size_bytes": a.get("size_bytes", 0),
        }
        for a in (out.get("attachments") or [])
    ]
    return out


def _validate_attachments(raw_atts: List[Any]) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    for att in raw_atts[:3]:
        filename = Path(att.filename.strip()).name
        if not filename:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid attachment filename.")
        ext = Path(filename).suffix.lower()
        if ext in BLOCKED_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Executable/script file type '{ext}' is not permitted for security reasons.",
            )
        raw_b64 = (att.data_base64 or "").strip()
        if not raw_b64:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Attachment '{filename}' has empty data.")
        b64_payload = raw_b64.split(",", 1)[1] if "," in raw_b64 else raw_b64
        try:
            decoded = base64.b64decode(b64_payload, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Attachment '{filename}' contains invalid base64 content.",
            )
        if len(decoded) > 5_000_000:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Attachment '{filename}' exceeds the 5 MB limit.",
            )
        cleaned.append(
            {
                "id": new_id(),
                "filename": filename,
                "content_type": (att.content_type or "application/octet-stream").strip(),
                "size_bytes": len(decoded),
                "data_base64": raw_b64,
            }
        )
    return cleaned


async def _resolve_counterpart_id(
    db: AsyncIOMotorDatabase, project: Dict[str, Any], sender: Dict[str, Any]
) -> Optional[str]:
    if normalize_role(sender.get("role")) == "freelancer":
        return await resolve_client_user_id(db, project)
    return project.get("freelancer_id")


def _counterpart_info(project: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, str]:
    if normalize_role(user.get("role")) == "freelancer":
        return {
            "name": project.get("client_name") or project.get("client_email") or "Client",
            "role": "client",
        }
    return {
        "name": project.get("freelancer_name") or "Freelancer",
        "role": "freelancer",
    }


# ==============================================================================
# TWO-WAY PROJECT MESSAGING ENDPOINTS
# ==============================================================================


@router.get("/api/messages/inbox")
async def get_messages_inbox(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """List project conversations, unread counts, and recent messages for the authenticated user."""
    projects_raw = await db.projects.find(_access_query(current_user), {"_id": 0}).sort("updated_at", -1).to_list(length=500)
    projects = [p for p in projects_raw if p.get("status") != "archived"]
    proj_map = {p["id"]: p for p in projects}
    proj_ids = list(proj_map.keys())
    uid = current_user["id"]

    if not proj_ids:
        return {"total_unread_messages": 0, "conversations": [], "recent_messages": []}

    all_msgs = (
        await db.project_messages.find({"project_id": {"$in": proj_ids}}, {"_id": 0, "attachments.data_base64": 0})
        .sort("created_at", -1)
        .to_list(length=1000)
    )

    by_project: Dict[str, List[Dict[str, Any]]] = {}
    for m in all_msgs:
        by_project.setdefault(m["project_id"], []).append(m)

    conversations = []
    total_unread = 0
    for p in projects:
        pid = p["id"]
        msgs = by_project.get(pid, [])
        unread_cnt = sum(
            1 for m in msgs if m.get("sender_id") != uid and uid not in (m.get("read_by") or [])
        )
        total_unread += unread_cnt
        latest = msgs[0] if msgs else None
        cp = _counterpart_info(p, current_user)
        preview = ""
        if latest:
            preview = latest.get("content") or (
                f"[{len(latest.get('attachments') or [])} attachment(s)]" if latest.get("attachments") else ""
            )
        conversations.append(
            {
                "project_id": pid,
                "project_name": p.get("name", ""),
                "project_status": p.get("status", ""),
                "counterpart_name": cp["name"],
                "counterpart_role": cp["role"],
                "last_message_preview": preview[:140],
                "last_message_sender": latest.get("sender_name", "") if latest else "",
                "last_message_at": latest.get("created_at") if latest else None,
                "unread_count": unread_cnt,
                "total_messages": len(msgs),
            }
        )

    # Sort conversations with newest message activity first
    conversations.sort(key=lambda c: c.get("last_message_at") or "", reverse=True)
    recent_messages = [_strip_message_bytes(m, uid) for m in all_msgs[:8]]

    return {
        "total_unread_messages": total_unread,
        "conversations": conversations,
        "recent_messages": recent_messages,
    }


@router.get("/api/projects/{project_id}/messages", response_model=ProjectMessagesThreadOut)
async def list_project_messages(
    project_id: str,
    mark_read: bool = Query(default=False),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    uid = current_user["id"]

    if mark_read:
        await db.project_messages.update_many(
            {"project_id": project_id, "sender_id": {"$ne": uid}, "read_by": {"$ne": uid}},
            {"$addToSet": {"read_by": uid}},
        )

    docs = (
        await db.project_messages.find({"project_id": project_id}, {"_id": 0, "attachments.data_base64": 0})
        .sort("created_at", 1)
        .to_list(length=500)
    )
    unread_cnt = sum(1 for m in docs if m.get("sender_id") != uid and uid not in (m.get("read_by") or []))
    cp = _counterpart_info(project, current_user)
    return {
        "project_id": project_id,
        "project_name": project.get("name", ""),
        "counterpart_name": cp["name"],
        "counterpart_role": cp["role"],
        "unread_count": unread_cnt,
        "messages": [_strip_message_bytes(d, uid) for d in docs],
    }


@router.post("/api/projects/{project_id}/messages", response_model=ProjectMessageOut, status_code=status.HTTP_201_CREATED)
async def send_project_message(
    project_id: str,
    payload: ProjectMessageCreate,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    clean_content = payload.content.strip()
    attachments = _validate_attachments(payload.attachments)
    if not clean_content and not attachments:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a message or attach a file.",
        )

    now = utc_now_iso()
    recipient_id = await _resolve_counterpart_id(db, project, current_user)
    sender_role = normalize_role(current_user.get("role"))

    doc = {
        "id": new_id(),
        "project_id": project_id,
        "project_name": project.get("name", ""),
        "sender_id": current_user["id"],
        "sender_name": current_user["name"],
        "sender_role": sender_role,
        "recipient_id": recipient_id,
        "content": clean_content,
        "attachments": attachments,
        "read_by": [current_user["id"]],
        "created_at": now,
    }
    await db.project_messages.insert_one(dict(doc))

    preview = clean_content[:100] if clean_content else f"Sent {len(attachments)} attachment(s)"
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role=sender_role,
        action="message_sent",
        summary=f"Sent message: '{preview}'",
        metadata={"message_id": doc["id"], "attachment_count": len(attachments)},
    )

    if recipient_id and recipient_id != current_user["id"]:
        await create_notification(
            db,
            user_id=recipient_id,
            project_id=project_id,
            notif_type="new_message",
            title=f"New Message on {project['name']}",
            message=f"{current_user['name']}: {preview}",
            link=f"/projects/{project_id}/messages",
        )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="project_message_received",
        actor=current_user,
        title=f"New Message: {project['name']}",
        message=f"{current_user['name']}: {preview}",
        link=f"/projects/{project_id}/messages",
        data={"message_id": doc["id"]},
    )

    return _strip_message_bytes(doc, current_user["id"])


@router.post("/api/projects/{project_id}/messages/read")
async def mark_project_messages_read(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    project = await get_authorized_project(project_id, current_user, db)
    uid = current_user["id"]
    res = await db.project_messages.update_many(
        {"project_id": project_id, "sender_id": {"$ne": uid}, "read_by": {"$ne": uid}},
        {"$addToSet": {"read_by": uid}},
    )
    if getattr(res, "modified_count", 0) > 0:
        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="messages_read",
            actor=current_user,
            title=f"Messages Read: {project['name']}",
            message=f"{current_user['name']} read project messages.",
            link=f"/projects/{project_id}/messages",
            data={"reader_id": uid},
        )
    return {"marked_read": getattr(res, "modified_count", 0)}


@router.get("/api/projects/{project_id}/messages/{message_id}/attachments/{attachment_id}")
async def download_message_attachment(
    project_id: str,
    message_id: str,
    attachment_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, current_user, db)
    msg = await db.project_messages.find_one({"id": message_id, "project_id": project_id}, {"_id": 0})
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    att = next((a for a in (msg.get("attachments") or []) if a["id"] == attachment_id), None)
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


# ==============================================================================
# TWO-WAY IDEA SUGGESTION ENDPOINTS
# ==============================================================================


@router.get("/api/ideas", response_model=List[ProjectIdeaOut])
async def list_all_accessible_ideas(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    projects = await db.projects.find(_access_query(current_user), {"_id": 0, "id": 1, "name": 1}).to_list(length=500)
    proj_ids = [p["id"] for p in projects]
    if not proj_ids:
        return []
    query: Dict[str, Any] = {"project_id": {"$in": proj_ids}}
    if status_filter and status_filter in ("Pending", "Approved", "Rejected"):
        query["status"] = status_filter
    docs = await db.project_ideas.find(query, {"_id": 0}).sort("created_at", -1).to_list(length=500)
    return docs


@router.get("/api/projects/{project_id}/ideas", response_model=List[ProjectIdeaOut])
async def list_project_ideas(
    project_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    await get_authorized_project(project_id, current_user, db)
    docs = await db.project_ideas.find({"project_id": project_id}, {"_id": 0}).sort("created_at", -1).to_list(length=200)
    return docs


@router.post("/api/projects/{project_id}/ideas", response_model=ProjectIdeaOut, status_code=status.HTTP_201_CREATED)
async def create_project_idea(
    project_id: str,
    payload: ProjectIdeaCreate,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Both assigned Freelancer and Client can suggest new ideas within an assigned project."""
    project = await get_authorized_project(project_id, current_user, db)
    sender_role = normalize_role(current_user.get("role"))
    target_role = "client" if sender_role == "freelancer" else "freelancer"
    recipient_id = await _resolve_counterpart_id(db, project, current_user)

    now = utc_now_iso()
    doc = {
        "id": new_id(),
        "project_id": project_id,
        "project_name": project.get("name", ""),
        "title": payload.title.strip(),
        "description": payload.description.strip(),
        "status": "Pending",
        "submitted_by_id": current_user["id"],
        "submitted_by_name": current_user["name"],
        "submitted_by_role": sender_role,
        "target_role": target_role,
        "decided_by_id": None,
        "decided_by_name": None,
        "decision_note": "",
        "decided_at": None,
        "created_at": now,
        "updated_at": now,
    }
    await db.project_ideas.insert_one(dict(doc))

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role=sender_role,
        action="idea_suggested",
        summary=f"Suggested idea '{doc['title']}'",
        metadata={"idea_id": doc["id"], "target_role": target_role},
    )

    if recipient_id and recipient_id != current_user["id"]:
        await create_notification(
            db,
            user_id=recipient_id,
            project_id=project_id,
            notif_type="idea_suggested",
            title=f"New Idea Suggested: {doc['title']}",
            message=f"{current_user['name']} suggested '{doc['title']}' on {project['name']}.",
            link=f"/projects/{project_id}/ideas",
        )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="idea_suggested",
        actor=current_user,
        title=f"New Idea Suggested: {doc['title']}",
        message=f"{current_user['name']} submitted an idea on {project['name']}.",
        link=f"/projects/{project_id}/ideas",
        data={"idea_id": doc["id"], "status": "Pending"},
    )

    return doc


@router.post("/api/projects/{project_id}/ideas/{idea_id}/decide", response_model=ProjectIdeaOut)
async def decide_project_idea(
    project_id: str,
    idea_id: str,
    payload: ProjectIdeaDecisionRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Allow ONLY the receiver of an idea suggestion to Approve or Reject it."""
    project = await get_authorized_project(project_id, current_user, db)
    idea = await db.project_ideas.find_one({"id": idea_id, "project_id": project_id}, {"_id": 0})
    if not idea:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Idea suggestion not found.")

    actor_role = normalize_role(current_user.get("role"))
    if idea.get("submitted_by_id") == current_user["id"] or idea.get("submitted_by_role") == actor_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the recipient of the idea suggestion can Approve or Reject it.",
        )

    if idea.get("status") != "Pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"This idea has already been marked as '{idea.get('status')}'.",
        )

    now = utc_now_iso()
    note = payload.decision_note.strip()
    updates = {
        "status": payload.decision,
        "decided_by_id": current_user["id"],
        "decided_by_name": current_user["name"],
        "decision_note": note,
        "decided_at": now,
        "updated_at": now,
    }
    await db.project_ideas.update_one({"id": idea_id}, {"$set": updates})

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=current_user["id"],
        actor_name=current_user["name"],
        actor_role=actor_role,
        action="idea_decided",
        summary=f"{payload.decision} idea '{idea['title']}'",
        metadata={"idea_id": idea_id, "decision": payload.decision, "decision_note": note},
    )

    sender_id = idea.get("submitted_by_id")
    if sender_id and sender_id != current_user["id"]:
        await create_notification(
            db,
            user_id=sender_id,
            project_id=project_id,
            notif_type="idea_decided",
            title=f"Idea {payload.decision}: {idea['title']}",
            message=f"{current_user['name']} {payload.decision.lower()} your idea '{idea['title']}' on {project['name']}.",
            link=f"/projects/{project_id}/ideas",
        )

    await ws_manager.broadcast_project_event(
        db,
        project=project,
        event="idea_decided",
        actor=current_user,
        title=f"Idea {payload.decision}: {idea['title']}",
        message=f"{current_user['name']} {payload.decision.lower()} '{idea['title']}'.",
        link=f"/projects/{project_id}/ideas",
        data={"idea_id": idea_id, "status": payload.decision},
    )

    updated = await db.project_ideas.find_one({"id": idea_id}, {"_id": 0})
    return updated
