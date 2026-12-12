from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from motor.motor_asyncio import AsyncIOMotorDatabase
from .auth_service import new_id, normalize_role, utc_now_iso
from .audit_service import create_notification, record_activity
from .ws_manager import ws_manager


def add_days_to_date(date_str: str, days: int) -> str:
    """Add integer days to a YYYY-MM-DD (or ISO) date string and return YYYY-MM-DD."""
    if not date_str:
        base = datetime.now(timezone.utc).date()
    else:
        try:
            base = datetime.fromisoformat(date_str.replace("Z", "+00:00")).date()
        except ValueError:
            base = datetime.now(timezone.utc).date()
    return (base + timedelta(days=days)).isoformat()


def calculate_scope_impact(project: Dict[str, Any], proposal: Dict[str, Any]) -> Dict[str, Any]:
    """Compute estimated scope, budget, deadline, and deliverable impact for a feature proposal."""
    current_budget = float(project.get("budget", 0) or 0)
    additional_cost = float(proposal.get("estimated_cost", 0) or 0)
    updated_budget = round(current_budget + additional_cost, 2)

    budget_pct = round((additional_cost / current_budget) * 100, 1) if current_budget > 0 else (100.0 if additional_cost > 0 else 0.0)

    current_days = int(project.get("duration_days", 0) or 0)
    additional_days = int(proposal.get("estimated_days", 0) or 0)
    updated_days = current_days + additional_days

    current_deadline = project.get("deadline", "")
    estimated_updated_deadline = add_days_to_date(current_deadline, additional_days)

    add_deliverables = proposal.get("additional_deliverables") or []
    deliv_count = len(add_deliverables)

    time_pct = (additional_days / current_days) * 100 if current_days > 0 else (100.0 if additional_days > 0 else 0.0)
    max_pct = max(budget_pct, time_pct)
    if max_pct >= 30 or additional_cost >= current_budget * 0.3:
        impact_level = "High"
    elif max_pct >= 12 or additional_days >= 3:
        impact_level = "Medium"
    else:
        impact_level = "Low"

    currency = project.get("currency", "₹")
    is_approved = proposal.get("status") == "approved"
    estimate_label = (
        "APPROVED — Applied to official project scope."
        if is_approved
        else "ESTIMATE — Official budget and deadline will not change until client approval."
    )

    impact_summary = (
        f"Adds +{additional_days} day(s) ({budget_pct}% budget change: +{currency}{additional_cost:,.0f}) "
        f"and {deliv_count} new deliverable(s)."
    )

    return {
        "is_estimate": not is_approved,
        "estimate_label": estimate_label,
        "currency": currency,
        "current_budget": current_budget,
        "additional_cost": additional_cost,
        "estimated_updated_budget": updated_budget,
        "budget_increase_percent": budget_pct,
        "current_duration_days": current_days,
        "additional_days": additional_days,
        "estimated_updated_duration_days": updated_days,
        "current_deadline": current_deadline,
        "estimated_updated_deadline": estimated_updated_deadline,
        "additional_deliverables_count": deliv_count,
        "additional_deliverables": add_deliverables,
        "overall_impact_level": impact_level,
        "impact_summary": impact_summary,
    }


async def apply_approved_proposal_to_scope(
    db: AsyncIOMotorDatabase,
    *,
    project: Dict[str, Any],
    proposal: Dict[str, Any],
    client_user: Dict[str, Any],
    comments: str,
) -> Dict[str, Any]:
    """
    Atomically apply an approved feature proposal to the official project scope:
    - Update confirmed requirements and deliverables checklist in ProjectBrief
    - Insert new Deliverables linked to this proposal and version
    - Update official project budget, duration_days, deadline, and current_version
    - Create immutable ScopeVersion snapshot
    - Write audit logs and send freelancer notifications
    """
    now = utc_now_iso()
    project_id = project["id"]

    # Idempotency guard: prevent duplicate scope version or double-counted budget for the same proposal
    existing_version = await db.scope_versions.find_one(
        {"project_id": project_id, "proposal_id": proposal["id"]}, {"_id": 0}
    )
    if existing_version:
        return existing_version

    # Re-fetch authoritative latest project state from MongoDB
    latest_project = await db.projects.find_one({"id": project_id}, {"_id": 0}) or project
    project = latest_project

    # Fetch existing deliverables before update
    prev_deliverables_docs = await db.deliverables.find(
        {"project_id": project_id}, {"_id": 0}
    ).to_list(length=500)
    prev_deliverable_titles = [d["title"] for d in prev_deliverables_docs]

    # Fetch or initialize ProjectBrief
    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    if not brief_doc:
        empty_brief = {
            "confirmed_requirements": [project.get("description") or f"Project: {project['name']}"],
            "unclear_requirements": [],
            "missing_information": [],
            "original_client_quotes": [],
            "deliverables_checklist": [
                {"title": d["title"], "description": d.get("description", ""), "category": d.get("category", "Core")}
                for d in prev_deliverables_docs
            ],
            "questions_for_client": [],
            "suggested_assumptions": [],
            "extracted_metadata": {
                "target_platform": "Not specified",
                "mentioned_budget": "Not specified",
                "mentioned_timeline": "Not specified",
                "client_goal_summary": project.get("description") or "Not specified",
            },
            "approved_features": [],
        }
        brief_doc = {
            "id": new_id(),
            "project_id": project_id,
            "raw_client_request": project.get("description") or "",
            "ai_mode": "manual",
            "ai_model": "manual",
            "original_snapshot": empty_brief,
            "current_brief": empty_brief,
            "created_by": project["freelancer_id"],
            "created_at": now,
            "updated_at": now,
        }
        await db.project_briefs.insert_one(dict(brief_doc))

    current_brief = brief_doc.get("current_brief", {})
    prev_reqs: List[str] = list(current_brief.get("confirmed_requirements", []))
    prev_approved_features: List[str] = list(current_brief.get("approved_features", []))

    budget_before = float(project.get("budget", 0) or 0)
    duration_before = int(project.get("duration_days", 0) or 0)
    deadline_before = project.get("deadline", "")

    previous_scope = {
        "confirmed_requirements": prev_reqs,
        "deliverables": prev_deliverable_titles,
        "approved_features": prev_approved_features,
        "budget": budget_before,
        "duration_days": duration_before,
        "deadline": deadline_before,
    }

    # Compute next sequential version (Version 2, Version 3, ...)
    existing_versions_count = await db.scope_versions.count_documents({"project_id": project_id})
    prev_version = int(project.get("current_version", 0) or 0)
    new_version = max(prev_version, existing_versions_count, 1) + 1
    version_label = f"Version {new_version}"

    # Update confirmed requirements & approved features
    added_req = f"[Approved Feature: {proposal['title']}] {proposal['description']}"
    new_reqs = prev_reqs + [added_req]
    new_approved_features = prev_approved_features + [proposal["title"]]

    new_checklist = list(current_brief.get("deliverables_checklist", []))
    new_deliverables_to_insert = []
    added_deliv_titles: List[str] = []

    for item in proposal.get("additional_deliverables", []):
        title = item.get("title", "").strip()
        if not title:
            continue
        desc = item.get("description", "").strip()
        added_deliv_titles.append(title)
        new_checklist.append(
            {
                "title": title,
                "description": desc,
                "category": f"Proposal ({proposal['title']})",
            }
        )
        new_deliverables_to_insert.append(
            {
                "id": new_id(),
                "project_id": project_id,
                "title": title,
                "description": desc,
                "category": f"Approved Feature: {proposal['title']}",
                "status": "pending",
                "is_completed": False,
                "source": "approved_proposal",
                "proposal_id": proposal["id"],
                "version_added": new_version,
                "created_at": now,
                "updated_at": now,
            }
        )

    if new_deliverables_to_insert:
        await db.deliverables.insert_many(new_deliverables_to_insert)

    updated_brief = {
        **current_brief,
        "confirmed_requirements": new_reqs,
        "approved_features": new_approved_features,
        "deliverables_checklist": new_checklist,
    }

    await db.project_briefs.update_one(
        {"project_id": project_id},
        {"$set": {"current_brief": updated_brief, "updated_at": now}},
    )

    add_cost = float(proposal.get("estimated_cost", 0) or 0)
    add_days = int(proposal.get("estimated_days", 0) or 0)

    # Calculate official updated budget & deadline deterministically from original baseline + all approved proposals
    approved_proposals = await db.feature_proposals.find(
        {"project_id": project_id, "status": "approved"}, {"_id": 0}
    ).to_list(length=500)
    if not any(p["id"] == proposal["id"] for p in approved_proposals):
        approved_proposals.append(proposal)

    orig_budget = float(project.get("original_budget", budget_before) or 0)
    orig_days = int(project.get("original_duration_days", duration_before) or 0)
    orig_deadline = project.get("original_deadline", deadline_before) or deadline_before

    total_approved_cost = sum(float(p.get("estimated_cost", 0) or 0) for p in approved_proposals)
    total_approved_days = sum(int(p.get("estimated_days", 0) or 0) for p in approved_proposals)

    budget_after = round(orig_budget + total_approved_cost, 2)
    duration_after = orig_days + total_approved_days
    deadline_after = add_days_to_date(orig_deadline, total_approved_days)

    approver_role = normalize_role(client_user.get("role"))
    project_updates: Dict[str, Any] = {
        "budget": budget_after,
        "duration_days": duration_after,
        "deadline": deadline_after,
        "current_version": new_version,
        "updated_at": now,
    }
    if approver_role == "client":
        project_updates["client_id"] = client_user["id"]

    await db.projects.update_one(
        {"id": project_id},
        {"$set": project_updates},
    )

    await db.feature_proposals.update_one(
        {"id": proposal["id"]},
        {
            "$set": {
                "status": "approved",
                "decided_by_id": client_user["id"],
                "decided_by_name": client_user["name"],
                "decided_at": now,
                "client_comments": comments,
                "updated_at": now,
            }
        },
    )

    updated_scope = {
        "confirmed_requirements": new_reqs,
        "deliverables": prev_deliverable_titles + added_deliv_titles,
        "approved_features": new_approved_features,
        "budget": budget_after,
        "duration_days": duration_after,
        "deadline": deadline_after,
    }

    version_doc = {
        "id": new_id(),
        "project_id": project_id,
        "version_number": new_version,
        "version_label": version_label,
        "change_type": "feature_approved",
        "feature_name": proposal["title"],
        "proposal_id": proposal["id"],
        "freelancer_name": proposal.get("proposed_by_name") or project.get("freelancer_name", ""),
        "client_name": project.get("client_name") or client_user["name"],
        "decision_date": now,
        "budget_before": budget_before,
        "budget_after": budget_after,
        "deadline_before": deadline_before,
        "deadline_after": deadline_after,
        "duration_days_before": duration_before,
        "duration_days_after": duration_after,
        "previous_scope": previous_scope,
        "updated_scope": updated_scope,
        "comments": comments,
        "created_at": now,
    }
    await db.scope_versions.insert_one(dict(version_doc))

    currency = project.get("currency", "₹")

    # Audit trail entries
    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=client_user["id"],
        actor_name=client_user["name"],
        actor_role=approver_role,
        action="client_approved",
        summary=f"Approved feature proposal '{proposal['title']}'",
        metadata={"proposal_id": proposal["id"], "comments": comments},
    )

    await record_activity(
        db,
        project_id=project_id,
        project_name=project["name"],
        actor_id=client_user["id"],
        actor_name=client_user["name"],
        actor_role=approver_role,
        action="scope_updated",
        summary=f"Official scope updated to {version_label} (+{len(added_deliv_titles)} deliverables)",
        metadata={"version_label": version_label, "feature_name": proposal["title"]},
    )

    if add_cost > 0:
        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=client_user["id"],
            actor_name=client_user["name"],
            actor_role=approver_role,
            action="budget_changed",
            summary=f"Budget updated from {currency}{budget_before:,.0f} to {currency}{budget_after:,.0f} (+{currency}{add_cost:,.0f})",
            metadata={"budget_before": budget_before, "budget_after": budget_after},
        )

    if add_days > 0:
        await record_activity(
            db,
            project_id=project_id,
            project_name=project["name"],
            actor_id=client_user["id"],
            actor_name=client_user["name"],
            actor_role=approver_role,
            action="deadline_changed",
            summary=f"Deadline extended by +{add_days} day(s): {deadline_before} → {deadline_after}",
            metadata={
                "deadline_before": deadline_before,
                "deadline_after": deadline_after,
                "duration_days_before": duration_before,
                "duration_days_after": duration_after,
            },
        )

    # Notify the other project party
    notify_target_id = project.get("client_id") if approver_role == "freelancer" else project.get("freelancer_id")
    if notify_target_id:
        await create_notification(
            db,
            user_id=notify_target_id,
            project_id=project_id,
            notif_type="proposal_approved",
            title=f"Proposal Approved: {proposal['title']}",
            message=f"{client_user['name']} approved '{proposal['title']}' on {project['name']}. Scope updated to {version_label}.",
            link=f"/projects/{project_id}/versions",
        )

        await create_notification(
            db,
            user_id=notify_target_id,
            project_id=project_id,
            notif_type="scope_updated",
            title=f"Official Scope Updated ({version_label})",
            message=f"Budget: {currency}{budget_after:,.0f} | Deadline: {deadline_after} ({duration_after} days).",
            link=f"/projects/{project_id}/comparison",
        )

    latest_proj_doc = await db.projects.find_one({"id": project_id}, {"_id": 0}) or project
    await ws_manager.broadcast_project_event(
        db,
        project=latest_proj_doc,
        event="proposal_approved",
        actor=client_user,
        title=f"Proposal Approved ({version_label})",
        message=f"{client_user['name']} approved '{proposal['title']}'. Budget: {currency}{budget_after:,.0f}, Deadline: {deadline_after}.",
        link=f"/projects/{project_id}/versions",
        data={
            "proposal_id": proposal["id"],
            "version_label": version_label,
            "current_version": new_version,
            "budget": budget_after,
            "deadline": deadline_after,
            "duration_days": duration_after,
        },
    )

    return version_doc
