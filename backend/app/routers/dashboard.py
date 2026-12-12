import asyncio
import asyncio
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..database import get_db
from ..dependencies import get_current_user
from ..services.auth_service import normalize_role

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


def _project_access_query(user: Dict[str, Any]) -> Dict[str, Any]:
    if normalize_role(user.get("role")) == "freelancer":
        return {"freelancer_id": user["id"]}
    email = user["email"].strip().lower()
    return {"$or": [{"client_id": user["id"]}, {"client_email": email}]}


@router.get("/stats")
async def get_dashboard_stats(
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncIOMotorDatabase = Depends(get_db),
):
    """Return live MongoDB-computed statistics, requests, projects, charts, and activity."""
    query = _project_access_query(current_user)
    current_role = normalize_role(current_user.get("role"))
    # Fetch user's projects and requests concurrently
    req_query = (
        {"client_id": current_user["id"]}
        if current_role == "client"
        else {"freelancer_id": current_user["id"]}
    )
    projects, requests_list = await asyncio.gather(
        db.projects.find(query, {"_id": 0}).sort("updated_at", -1).to_list(length=1000),
        db.project_requests.find(req_query, {"_id": 0, "attachments.data_base64": 0})
        .sort("created_at", -1)
        .to_list(length=500),
    )

    # Deduplicate safely by id just in case legacy records exist
    seen_pids = set()
    unique_projects: List[Dict[str, Any]] = []
    for p in projects:
        pid = p.get("id")
        if pid and pid not in seen_pids:
            seen_pids.add(pid)
            unique_projects.append(p)
    projects = unique_projects

    non_archived_projects = [p for p in projects if p.get("status") != "archived"]
    non_archived_ids = [p["id"] for p in non_archived_projects]
    open_projects_list = [p for p in non_archived_projects if p.get("status") != "completed"]
    open_project_ids = [p["id"] for p in open_projects_list]

    proj_budget_map = {p["id"]: p for p in projects}
    for r in requests_list:
        linked = proj_budget_map.get(r.get("project_id"))
        if linked:
            r["current_project_budget"] = linked.get("budget")
            r["current_project_deadline"] = linked.get("deadline")

    pending_requests = sum(1 for r in requests_list if r.get("status") == "pending")
    accepted_requests = sum(1 for r in requests_list if r.get("status") == "accepted")
    rejected_requests = sum(1 for r in requests_list if r.get("status") == "rejected")

    total_projects = len(projects)
    active_projects = len(open_projects_list)
    open_projects = active_projects
    completed_projects = sum(1 for p in projects if p.get("status") == "completed")
    brief_pending_projects = sum(1 for p in projects if p.get("status") == "brief_pending")
    scope_review_projects = sum(1 for p in projects if p.get("status") == "scope_review")
    in_dev_projects = sum(1 for p in projects if p.get("status") in ("active", "planning", "on_hold"))
    archived_projects = sum(1 for p in projects if p.get("status") == "archived")
    pending_scope_projects = [
        p for p in open_projects_list if p.get("initial_scope_status") == "pending_client_approval"
    ]
    revision_scope_projects = [
        p for p in open_projects_list if p.get("initial_scope_status") == "revision_requested"
    ]
    pending_initial_scope = len(pending_scope_projects)
    revision_requested_scopes = len(revision_scope_projects)

    proposal_query: Dict[str, Any] = (
        {"project_id": {"$in": non_archived_ids}} if non_archived_ids else {"project_id": "__none__"}
    )
    if current_role == "client":
        proposal_query["status"] = {"$ne": "draft"}

    projects_to_preview = open_projects_list[:5] if open_projects_list else non_archived_projects[:5]
    preview_ids = [p["id"] for p in projects_to_preview]

    msg_coll = getattr(db, "project_messages", None)
    idea_coll = getattr(db, "project_ideas", None)
    uid = current_user["id"]

    async def _empty_list() -> List[Dict[str, Any]]:
        return []

    (
        proposals,
        open_clarifications,
        recent_activities,
        unread_notifications,
        recent_notifications,
        all_messages_raw,
        all_ideas_raw,
        preview_briefs,
        preview_deliverables,
    ) = await asyncio.gather(
        db.feature_proposals.find(proposal_query, {"_id": 0}).to_list(length=2000)
        if non_archived_ids
        else _empty_list(),
        db.clarifications.find(
            {
                "project_id": {"$in": open_project_ids},
                "status": {"$in": ["pending", "needs_freelancer_clarification", "answered"]},
            },
            {"_id": 0, "id": 1, "project_id": 1, "status": 1},
        ).to_list(length=2000)
        if open_project_ids
        else _empty_list(),
        db.activity_logs.find({"project_id": {"$in": non_archived_ids}}, {"_id": 0})
        .sort("created_at", -1)
        .limit(10)
        .to_list(length=10)
        if non_archived_ids
        else _empty_list(),
        db.notifications.count_documents({"user_id": uid, "is_read": False}),
        db.notifications.find({"user_id": uid}, {"_id": 0}).sort("created_at", -1).limit(5).to_list(length=5),
        msg_coll.find(
            {"project_id": {"$in": non_archived_ids}},
            {"_id": 0, "attachments.data_base64": 0},
        )
        .sort("created_at", -1)
        .to_list(length=2000)
        if msg_coll is not None and non_archived_ids
        else _empty_list(),
        idea_coll.find({"project_id": {"$in": non_archived_ids}}, {"_id": 0})
        .sort("created_at", -1)
        .to_list(length=1000)
        if idea_coll is not None and non_archived_ids
        else _empty_list(),
        db.project_briefs.find({"project_id": {"$in": preview_ids}}, {"_id": 0, "project_id": 1}).to_list(length=50)
        if preview_ids
        else _empty_list(),
        db.deliverables.find(
            {"project_id": {"$in": preview_ids}},
            {"_id": 0, "project_id": 1, "is_completed": 1},
        ).to_list(length=2000)
        if preview_ids
        else _empty_list(),
    )

    open_id_set = set(open_project_ids)
    open_proposals = [pr for pr in proposals if pr.get("project_id") in open_id_set]

    pending_approval_list = [pr for pr in open_proposals if pr.get("status") == "pending_approval"]
    mod_requested_list = [pr for pr in open_proposals if pr.get("status") == "modification_requested"]

    pending_approvals = len(pending_approval_list)
    approved_proposals = sum(1 for pr in proposals if pr.get("status") == "approved")
    rejected_proposals = sum(1 for pr in proposals if pr.get("status") == "rejected")
    modification_requested = len(mod_requested_list)
    draft_proposals = sum(1 for pr in proposals if pr.get("status") == "draft")

    client_pending_clars = [c for c in open_clarifications if c.get("status") == "pending"]
    freelancer_action_clars = [
        c for c in open_clarifications if c.get("status") in ("needs_freelancer_clarification", "answered")
    ]
    pending_clarifications = len(client_pending_clars)
    freelancer_clarifications = len(freelancer_action_clars)

    project_status_chart = [
        {"name": "Brief Prep", "count": brief_pending_projects},
        {"name": "Scope Review", "count": scope_review_projects},
        {"name": "In Development", "count": in_dev_projects},
        {"name": "Completed", "count": completed_projects},
        {"name": "Archived", "count": archived_projects},
    ]

    proposal_status_chart = [
        {"name": "Pending", "count": pending_approvals},
        {"name": "Approved", "count": approved_proposals},
        {"name": "Rejected", "count": rejected_proposals},
        {"name": "Mod Req", "count": modification_requested},
    ]
    if current_role == "freelancer":
        proposal_status_chart.insert(0, {"name": "Draft", "count": draft_proposals})

    if msg_coll is not None and non_archived_ids:
        unread_messages = sum(
            1 for m in all_messages_raw if m.get("sender_id") != uid and uid not in (m.get("read_by") or [])
        )
        recent_messages = [
            {
                **m,
                "attachments": [
                    {
                        "id": a["id"],
                        "filename": a["filename"],
                        "content_type": a.get("content_type", "application/octet-stream"),
                        "size_bytes": a.get("size_bytes", 0),
                    }
                    for a in (m.get("attachments") or [])
                ],
                "is_read_by_me": uid in (m.get("read_by") or []),
            }
            for m in all_messages_raw[:5]
        ]
    else:
        unread_messages = 0
        recent_messages = []

    if idea_coll is not None and non_archived_ids:
        pending_ideas = sum(
            1 for i in all_ideas_raw if i.get("status") == "Pending" and i.get("project_id") in open_id_set
        )
        ideas_for_me_list = [
            i
            for i in all_ideas_raw
            if i.get("status") == "Pending"
            and i.get("target_role") == current_role
            and i.get("project_id") in open_id_set
        ]
        pending_ideas_for_me = len(ideas_for_me_list)
        recent_ideas = all_ideas_raw[:5]
    else:
        ideas_for_me_list = []
        pending_ideas = 0
        pending_ideas_for_me = 0
        recent_ideas = []

    brief_pid_set = {b["project_id"] for b in preview_briefs if b.get("project_id")}
    deliv_totals_map: Dict[str, int] = {}
    deliv_done_map: Dict[str, int] = {}
    for d in preview_deliverables:
        dpid = d.get("project_id")
        if dpid:
            deliv_totals_map[dpid] = deliv_totals_map.get(dpid, 0) + 1
            if d.get("is_completed"):
                deliv_done_map[dpid] = deliv_done_map.get(dpid, 0) + 1

    pend_props_map: Dict[str, int] = {}
    for pr in pending_approval_list:
        ppid = pr.get("project_id")
        if ppid:
            pend_props_map[ppid] = pend_props_map.get(ppid, 0) + 1

    pend_clar_map: Dict[str, int] = {}
    for cl in client_pending_clars:
        cpid = cl.get("project_id")
        if cpid:
            pend_clar_map[cpid] = pend_clar_map.get(cpid, 0) + 1

    recent_projects: List[Dict[str, Any]] = []
    for p in projects_to_preview:
        pid = p["id"]
        recent_projects.append(
            {
                **p,
                "initial_scope_status": p.get("initial_scope_status", "not_shared"),
                "has_brief": pid in brief_pid_set,
                "deliverables_total": deliv_totals_map.get(pid, 0),
                "deliverables_completed": deliv_done_map.get(pid, 0),
                "pending_proposals_count": pend_props_map.get(pid, 0),
                "pending_clarifications_count": pend_clar_map.get(pid, 0),
            }
        )

    if current_role == "freelancer":
        role_queue_counts = [
            pending_requests,
            modification_requested,
            revision_requested_scopes,
            freelancer_clarifications,
            pending_ideas_for_me,
            unread_messages,
        ]
    else:
        role_queue_counts = [
            pending_initial_scope,
            pending_approvals,
            pending_clarifications,
            pending_ideas_for_me,
            unread_messages,
        ]

    pending_actions_total = sum(role_queue_counts)
    pending_action_areas = sum(1 for c in role_queue_counts if c > 0)

    def _unique_pids(items: List[Dict[str, Any]]) -> List[str]:
        seen: List[str] = []
        for x in items:
            pid = x.get("project_id") or x.get("id")
            if pid and pid not in seen:
                seen.append(pid)
        return seen

    def _single_project_only(items: List[Dict[str, Any]]) -> Optional[str]:
        pids = _unique_pids(items)
        return pids[0] if len(pids) == 1 else None

    def _first_project_id(items: List[Dict[str, Any]]) -> Optional[str]:
        pids = _unique_pids(items)
        return pids[0] if pids else None

    unread_msgs_list = [
        m
        for m in (all_messages_raw if msg_coll is not None and non_archived_ids else [])
        if m.get("sender_id") != uid and uid not in (m.get("read_by") or [])
    ]

    action_targets = {
        "pending_initial_scope_project_id": _single_project_only(pending_scope_projects),
        "pending_initial_scope_first_project_id": _first_project_id(pending_scope_projects),
        "revision_requested_project_id": _single_project_only(revision_scope_projects),
        "revision_requested_first_project_id": _first_project_id(revision_scope_projects),
        "pending_approvals_project_id": _single_project_only(pending_approval_list),
        "pending_approvals_first_project_id": _first_project_id(pending_approval_list),
        "modification_requested_project_id": _single_project_only(mod_requested_list),
        "modification_requested_first_project_id": _first_project_id(mod_requested_list),
        "pending_clarifications_project_id": _single_project_only(client_pending_clars),
        "pending_clarifications_first_project_id": _first_project_id(client_pending_clars),
        "freelancer_clarifications_project_id": _single_project_only(freelancer_action_clars),
        "freelancer_clarifications_first_project_id": _first_project_id(freelancer_action_clars),
        "pending_ideas_project_id": _single_project_only(ideas_for_me_list),
        "pending_ideas_first_project_id": _first_project_id(ideas_for_me_list),
        "unread_messages_project_id": _single_project_only(unread_msgs_list),
        "unread_messages_first_project_id": _first_project_id(unread_msgs_list),
    }

    return {
        "kpis": {
            "total_projects": total_projects,
            "active_projects": active_projects,
            "open_projects": open_projects,
            "completed_projects": completed_projects,
            "pending_requests": pending_requests,
            "accepted_requests": accepted_requests,
            "rejected_requests": rejected_requests,
            "pending_clarifications": pending_clarifications,
            "freelancer_clarifications": freelancer_clarifications,
            "pending_initial_scope": pending_initial_scope,
            "revision_requested_scopes": revision_requested_scopes,
            "pending_approvals": pending_approvals,
            "approved_proposals": approved_proposals,
            "rejected_proposals": rejected_proposals,
            "modification_requested": modification_requested,
            "unread_notifications": unread_notifications,
            "unread_messages": unread_messages,
            "pending_ideas": pending_ideas,
            "pending_ideas_for_me": pending_ideas_for_me,
            "pending_actions_total": pending_actions_total,
            "pending_action_areas": pending_action_areas,
        },
        "action_targets": action_targets,
        "charts": {
            "project_status": project_status_chart,
            "proposal_status": proposal_status_chart,
        },
        "recent_requests": requests_list[:5],
        "recent_projects": recent_projects,
        "recent_activities": recent_activities,
        "recent_notifications": recent_notifications,
        "recent_messages": recent_messages,
        "recent_ideas": recent_ideas,
    }
