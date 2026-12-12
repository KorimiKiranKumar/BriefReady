import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..config import settings
from .ai_service import _call_gemini_json, _call_openai_json
from .auth_service import new_id, utc_now_iso

RISK_SUMMARY_PROMPT = """You are BriefReady AI, a senior software delivery risk analyst.
Given real, deterministic project risk scores, contributing DB facts, and identified risk factors, write a clear, factual executive risk summary and refine factor explanations without inventing data.
Return STRICT JSON:
{
  "ai_summary": "2-4 sentence factual summary referencing actual project signals (or Unknown gaps)",
  "factor_enhancements": {
    "<risk_key>": {
      "reason": "refined explanation grounded strictly in provided data",
      "consequence": "specific project impact",
      "prevention": "concrete preventive action"
    }
  }
}
CRITICAL RULES:
1. Never invent statistics, probabilities, or missing metrics.
2. Never claim the risk score is a statistically validated failure probability.
3. Keep all Unknown fields explicitly described as Unknown."""

DEFAULT_WEIGHTS: Dict[str, float] = {
    "budget_weight": 20.0,
    "deadline_weight": 18.0,
    "requirement_weight": 16.0,
    "technical_weight": 12.0,
    "scope_creep_weight": 14.0,
    "communication_weight": 10.0,
    "delivery_weight": 10.0,
}

SEVERITY_ORDER = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}


def _score_to_severity(score: float) -> str:
    if score >= 80:
        return "Critical"
    if score >= 60:
        return "High"
    if score >= 30:
        return "Medium"
    return "Low"


def _overall_to_category(score: float) -> str:
    if score >= 80:
        return "Critical Risk"
    if score >= 60:
        return "High Risk"
    if score >= 30:
        return "Medium Risk"
    return "Low Risk"


def _parse_date(date_str: Optional[str]) -> Optional[datetime.date]:
    if not date_str:
        return None
    try:
        return datetime.fromisoformat(str(date_str).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _age_days(iso_str: Optional[str]) -> int:
    if not iso_str:
        return 0
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - dt).days)
    except ValueError:
        return 0


async def get_effective_risk_config(
    db: AsyncIOMotorDatabase, *, project_id: Optional[str] = None
) -> Dict[str, Any]:
    now = utc_now_iso()
    if project_id:
        proj_cfg = await db.risk_configs.find_one({"scope_key": f"project:{project_id}"}, {"_id": 0})
        if proj_cfg:
            return proj_cfg
    global_cfg = await db.risk_configs.find_one({"scope_key": "global"}, {"_id": 0})
    if global_cfg:
        return global_cfg
    return {
        "id": new_id(),
        "scope_key": f"project:{project_id}" if project_id else "global",
        "project_id": project_id,
        "weights": dict(DEFAULT_WEIGHTS),
        "is_custom": False,
        "updated_by": None,
        "updated_at": now,
    }


async def generate_risk_assessment(
    db: AsyncIOMotorDatabase,
    *,
    project: Dict[str, Any],
    current_user: Dict[str, Any],
    use_ai_explanation: bool = True,
) -> Dict[str, Any]:
    """
    Analyze real BriefReady database records for a project and compute a transparent,
    weighted 7-category Risk Assessment with actionable prevention & history tracking.
    """
    project_id = project["id"]
    now = utc_now_iso()
    currency = project.get("currency", "₹") or "₹"
    today = datetime.now(timezone.utc).date()

    # Load authoritative records from existing collections
    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    latest_estimate = await db.project_estimates.find_one(
        {"project_id": project_id}, {"_id": 0}, sort=[("created_at", -1)]
    )
    clarifications = await db.clarifications.find({"project_id": project_id}, {"_id": 0}).to_list(length=500)
    deliverables = await db.deliverables.find({"project_id": project_id}, {"_id": 0}).to_list(length=500)
    proposals = await db.feature_proposals.find({"project_id": project_id}, {"_id": 0}).to_list(length=500)
    versions = await db.scope_versions.find({"project_id": project_id}, {"_id": 0}).to_list(length=200)

    previous_assessment = await db.project_risk_assessments.find_one(
        {"project_id": project_id}, {"_id": 0}, sort=[("created_at", -1)]
    )
    saved_actions_docs = await db.project_risk_actions.find({"project_id": project_id}, {"_id": 0}).to_list(length=200)
    actions_map = {a["risk_key"]: a for a in saved_actions_docs}

    cfg = await get_effective_risk_config(db, project_id=project_id)
    weights = {**DEFAULT_WEIGHTS, **(cfg.get("weights") or {})}

    # Track data completeness honestly (never invent unavailable fields)
    data_completeness: Dict[str, str] = {
        "project_budget": f"{currency}{float(project.get('budget', 0)):,.0f}" if project.get("budget") is not None else "Unknown",
        "project_deadline": project.get("deadline") or "Unknown",
        "project_brief": "Available" if brief_doc else "Unknown",
        "feasibility_estimate": "Available" if latest_estimate else "Unknown",
        "deliverables": f"{len(deliverables)} item(s)" if deliverables else "Unknown",
        "clarifications": f"{len(clarifications)} item(s)" if clarifications else "None logged",
        "feature_proposals": f"{len(proposals)} item(s)" if proposals else "None logged",
    }

    risk_factors: List[Dict[str, Any]] = []

    def add_factor(
        risk_key: str,
        title: str,
        category: str,
        severity: str,
        score_impact: float,
        actual_data: str,
        reason: str,
        consequence: str,
        prevention: str,
    ) -> None:
        tracked = actions_map.get(risk_key) or {}
        action_status = tracked.get("status", "open")
        res_note = tracked.get("resolution_note", "")
        updated_at = tracked.get("updated_at")
        risk_factors.append(
            {
                "risk_key": risk_key,
                "title": title,
                "category": category,
                "severity": severity,
                "score_impact": round(score_impact, 1),
                "actual_data": actual_data,
                "reason": reason,
                "consequence": consequence,
                "prevention": prevention,
                "action_status": action_status,
                "resolution_note": res_note,
                "updated_at": updated_at,
            }
        )

    # ------------------------------------------------------------------
    # A. BUDGET RISK
    # ------------------------------------------------------------------
    client_budget = float(project.get("budget", 0) or 0)
    if latest_estimate:
        bv = latest_estimate.get("budget_variance") or {}
        b_status = bv.get("status", "Unknown")
        est_min = float(bv.get("estimated_min_cost", 0) or 0)
        est_max = float(bv.get("estimated_max_cost", 0) or 0)
        var_pct = float(bv.get("variance_percent", 0) or 0)
        cont_amt = float(latest_estimate.get("contingency_amount", 0) or 0)

        if b_status == "UNDER-SCOPED":
            budget_score = min(96.0, round(65.0 + abs(var_pct) * 0.6, 1))
            sev = "Critical" if budget_score >= 80 else "High"
            add_factor(
                "budget_insufficiency",
                "Budget Insufficiency",
                "Budget Risk",
                sev,
                budget_score,
                f"Client budget: {currency}{client_budget:,.0f} vs Estimated range: {currency}{est_min:,.0f}–{currency}{est_max:,.0f} ({var_pct}% variance).",
                "The client's available budget is significantly lower than the estimated development cost for the requested modules.",
                "The freelancer may be unable to complete all requested functionalities within the agreed budget, increasing abandonment or quality shortcuts.",
                "Increase the project budget, reduce non-essential features, or divide delivery into multiple funded phases.",
            )
        elif b_status == "ALIGNED":
            budget_score = 35.0 if cont_amt <= 0 else 22.0
            if cont_amt <= 0:
                add_factor(
                    "zero_contingency_buffer",
                    "Missing Contingency Allowance",
                    "Budget Risk",
                    "Medium",
                    budget_score,
                    f"Budget aligned ({currency}{client_budget:,.0f}), Contingency allowance: {currency}0.",
                    "No contingency buffer is allocated to absorb minor scope clarifications or integration edge cases.",
                    "Even small unexpected technical tasks could push the project over budget.",
                    "Maintain a 10% contingency reserve or enforce strict Feature Proposals for any additions.",
                )
        else:
            budget_score = 10.0
        budget_data_status = "observed"
        budget_summary = f"Budget status: {b_status} ({currency}{client_budget:,.0f} vs {currency}{est_min:,.0f}–{currency}{est_max:,.0f})."
    else:
        budget_data_status = "Unknown"
        if client_budget <= 0:
            budget_score = 65.0
            add_factor(
                "budget_unspecified_or_zero",
                "Missing or Zero Project Budget",
                "Budget Risk",
                "High",
                65.0,
                f"Stored budget: {currency}{client_budget:,.0f}; Feasibility Estimate: Unknown.",
                "Project budget is zero or unverified, and no effort/cost estimate has been generated yet.",
                "Work may proceed without commercial alignment, creating severe payment and scope disputes.",
                "Run the Budget & Effort Feasibility Estimator and confirm a funded project budget before development.",
            )
        else:
            budget_score = 30.0
            add_factor(
                "budget_estimate_unknown",
                "Budget Feasibility Not Yet Evaluated",
                "Budget Risk",
                "Medium",
                30.0,
                f"Client budget: {currency}{client_budget:,.0f}; Estimated cost: Unknown.",
                "No AI Complexity & Budget Feasibility Estimate has been generated yet to validate whether the budget covers the scope.",
                "Budget shortfalls may remain hidden until mid-development.",
                "Run the Budget & Effort Estimator to verify client budget sufficiency against module hours.",
            )
        budget_summary = f"Client budget: {currency}{client_budget:,.0f}; Estimated cost: Unknown."

    # ------------------------------------------------------------------
    # B. DEADLINE RISK
    # ------------------------------------------------------------------
    deadline_str = project.get("deadline")
    deadline_date = _parse_date(deadline_str)
    remaining_days = (deadline_date - today).days if deadline_date else None
    is_finished = project.get("status") in ("completed", "archived")

    if latest_estimate and latest_estimate.get("timeline_feasibility"):
        tf = latest_estimate["timeline_feasibility"]
        tl_status = tf.get("status", "Unknown")
        est_cal = int(tf.get("estimated_calendar_days", 0) or 0)
        est_work = int(tf.get("estimated_working_days", 0) or 0)
        req_days = int(tf.get("requested_duration_days", project.get("duration_days", 0)) or 0)
        est_hrs = float(latest_estimate.get("total_engineering_hours", 0) or 0)

        if deadline_date and remaining_days is not None and remaining_days < 0 and not is_finished:
            deadline_score = 95.0
            add_factor(
                "deadline_overdue",
                "Project Deadline Already Passed",
                "Deadline Risk",
                "Critical",
                95.0,
                f"Deadline {deadline_str} passed {abs(remaining_days)} day(s) ago while project status is '{project.get('status')}'.",
                "The target delivery date has elapsed before project completion.",
                "Delayed delivery impacts client launch plans and damages stakeholder trust.",
                "Immediately revise the official deadline via mutual agreement or prioritize remaining deliverables.",
            )
        elif tl_status == "UNREALISTIC":
            gap = max(1, est_work - max(req_days, 0))
            deadline_score = min(95.0, round(78.0 + gap * 2.0, 1))
            add_factor(
                "unrealistic_deadline",
                "Unrealistic Delivery Deadline",
                "Deadline Risk",
                "Critical" if deadline_score >= 80 else "High",
                deadline_score,
                f"Requested: {req_days} days (due {deadline_str or 'Unknown'}) vs Estimated: {est_work} working / {est_cal} calendar days ({est_hrs} hrs).",
                "The requested delivery window is shorter than the engineering hours required, leaving no margin for QA or clarifications.",
                "Rushed coding increases defects, missed milestones, and late delivery.",
                f"Extend the deadline to at least {est_cal} calendar days or split non-essential features into a later phase.",
            )
        elif tl_status == "TIGHT":
            deadline_score = 55.0
            add_factor(
                "tight_deadline_margin",
                "Tight Schedule Margin",
                "Deadline Risk",
                "Medium",
                55.0,
                f"Requested: {req_days} days vs Recommended: {est_cal} calendar days ({est_work} working days).",
                "Schedule covers core coding hours but has minimal buffer for review cycles and bug fixing.",
                "Any delayed client feedback or mid-project change will push delivery past the deadline.",
                "Resolve open clarifications immediately and enforce strict milestone checkpoints.",
            )
        elif tl_status == "FEASIBLE":
            deadline_score = 22.0
        else:
            deadline_score = 10.0

        if deadline_date and remaining_days is not None and 0 <= remaining_days <= 3 and not is_finished:
            pending_delivs = sum(1 for d in deliverables if not d.get("is_completed"))
            if pending_delivs > 0:
                deadline_score = min(100.0, max(deadline_score, 75.0))
                add_factor(
                    "imminent_deadline_pending_work",
                    "Imminent Deadline with Incomplete Deliverables",
                    "Deadline Risk",
                    "High",
                    75.0,
                    f"{remaining_days} day(s) remaining until {deadline_str} with {pending_delivs} incomplete deliverable(s).",
                    "Very little time remains before the target deadline while deliverables are still pending.",
                    "High risk of missed milestone or incomplete testing before handover.",
                    "Triage remaining deliverables immediately and confirm whether a deadline extension is needed.",
                )
        deadline_data_status = "observed"
        deadline_summary = f"Timeline feasibility: {tl_status} ({req_days}d allotted vs {est_cal}d estimated)."
    elif deadline_date:
        deadline_data_status = "partial"
        if remaining_days is not None and remaining_days < 0 and not is_finished:
            deadline_score = 90.0
            add_factor(
                "deadline_overdue",
                "Project Deadline Already Passed",
                "Deadline Risk",
                "Critical",
                90.0,
                f"Deadline {deadline_str} passed {abs(remaining_days)} day(s) ago; Estimated hours: Unknown.",
                "The project deadline has elapsed before completion.",
                "Delivery is officially overdue.",
                "Set an updated realistic delivery date and complete an effort estimate.",
            )
        elif remaining_days is not None and remaining_days <= 3 and not is_finished:
            deadline_score = 65.0
            add_factor(
                "imminent_deadline_unestimated",
                "Short Remaining Time Without Effort Estimate",
                "Deadline Risk",
                "High",
                65.0,
                f"{remaining_days} day(s) left until {deadline_str}; Estimated hours: Unknown.",
                "Deadline is within 3 days and engineering effort has not been estimated.",
                "High risk of missed delivery.",
                "Run the Feasibility Estimator and confirm milestone readiness.",
            )
        else:
            deadline_score = 28.0
        deadline_summary = f"Due {deadline_str} ({remaining_days}d remaining); Estimated hours: Unknown."
    else:
        deadline_data_status = "Unknown"
        deadline_score = 40.0
        deadline_summary = "Deadline and estimated duration: Unknown."

    # ------------------------------------------------------------------
    # C. REQUIREMENT RISK
    # ------------------------------------------------------------------
    curr_brief = (brief_doc or {}).get("current_brief") or {}
    unclear_list = [
        u for u in (curr_brief.get("unclear_requirements") or [])
        if "no ambiguous phrases" not in u.lower()
    ]
    missing_list = curr_brief.get("missing_information") or []
    pending_clars = [c for c in clarifications if c.get("status") in ("pending", "needs_freelancer_clarification")]
    init_scope_status = project.get("initial_scope_status", "not_shared")

    if not brief_doc:
        req_data_status = "Unknown"
        req_score = 60.0
        add_factor(
            "missing_structured_brief",
            "No Structured Project Brief Generated",
            "Requirement Risk",
            "High",
            60.0,
            "Project Brief: Unknown (not generated or saved yet).",
            "Client requirements have not been analyzed into confirmed, unclear, and missing specifications.",
            "Development without a structured brief leads to mismatched expectations and rework.",
            "Generate and save the AI Project Brief before starting implementation.",
        )
        req_summary = "Structured Project Brief: Unknown (not generated yet)."
    else:
        req_data_status = "observed"
        req_score = min(
            100.0,
            round(
                len(unclear_list) * 10.0
                + min(30.0, len(missing_list) * 5.0)
                + min(30.0, len(pending_clars) * 12.0)
                + (15.0 if init_scope_status != "approved" else 0.0),
                1,
            ),
        )
        if unclear_list or len(missing_list) >= 3:
            add_factor(
                "requirement_ambiguity",
                "Requirement Ambiguity & Missing Specifications",
                "Requirement Risk",
                "High" if (len(unclear_list) >= 3 or len(missing_list) >= 6) else "Medium",
                min(85.0, len(unclear_list) * 12.0 + len(missing_list) * 4.0),
                f"{len(unclear_list)} unclear item(s) and {len(missing_list)} missing specification(s) in current brief.",
                "Multiple requirements remain ambiguous or lack key technical details (such as gateway, shipping, hosting, or roles).",
                "Misunderstandings may cause repeated rework, unexpected costs, and delivery delays.",
                "Send clarification questions to the client and lock confirmed specifications before coding.",
            )
        if pending_clars:
            add_factor(
                "unanswered_clarifications",
                "Unanswered Clarification Questions",
                "Requirement Risk",
                "High" if len(pending_clars) >= 3 else "Medium",
                min(80.0, len(pending_clars) * 18.0),
                f"{len(pending_clars)} clarification question(s) still awaiting response.",
                "Open clarification questions remain unresolved between Client and Freelancer.",
                "Building modules with open questions risks implementing the wrong behavior.",
                "Obtain client answers and apply them to the Project Brief before locking scope.",
            )
        if init_scope_status != "approved" and (proposals or project.get("status") == "active"):
            add_factor(
                "unapproved_initial_scope",
                "Initial Scope (Version 1) Not Yet Approved",
                "Requirement Risk",
                "High",
                65.0,
                f"Initial scope status: '{init_scope_status}', Project status: '{project.get('status')}'.",
                "Active work or feature proposals are occurring before the client has signed off on Version 1.",
                "Without a locked Version 1 baseline, scope boundaries cannot be enforced.",
                "Share the finalized brief and obtain client confirmation for Version 1.",
            )
        req_summary = f"{len(unclear_list)} unclear, {len(missing_list)} missing specs, {len(pending_clars)} open clarifications, scope: {init_scope_status}."

    # ------------------------------------------------------------------
    # D. TECHNICAL COMPLEXITY RISK
    # ------------------------------------------------------------------
    if latest_estimate and latest_estimate.get("modules"):
        tech_data_status = "observed"
        mods = latest_estimate["modules"]
        high_mods = [m for m in mods if m.get("complexity") == "High"]
        int_mods = [m for m in mods if m.get("category") == "Integration"]
        overall_comp = latest_estimate.get("overall_complexity", "Low")
        base_comp = {"High": 30.0, "Medium": 15.0, "Low": 5.0}.get(overall_comp, 10.0)
        tech_score = min(100.0, round(base_comp + len(high_mods) * 20.0 + len(int_mods) * 10.0, 1))

        if len(high_mods) >= 2 or overall_comp == "High":
            add_factor(
                "high_complexity_modules",
                "High Technical Complexity & Integration Dependencies",
                "Technical Risk",
                "High" if len(high_mods) >= 2 else "Medium",
                tech_score,
                f"{len(mods)} modules total; {len(high_mods)} High-complexity module(s); {len(int_mods)} external integration(s) ({', '.join(m['module_name'] for m in high_mods[:3])}).",
                "Multiple high-complexity modules or third-party integrations increase architectural coupling and edge-case failure surface.",
                "Integration errors, webhook failures, or complex state bugs can delay testing and deployment.",
                "Break complex modules into smaller incremental milestones and validate third-party API credentials/sandboxes early.",
            )
        tech_summary = f"{overall_comp} complexity across {len(mods)} module(s) ({len(high_mods)} High, {len(int_mods)} Integrations)."
    else:
        skills = project.get("required_skills") or []
        tech_data_status = "Unknown" if not skills else "partial"
        tech_score = 35.0 if len(skills) >= 4 else 20.0
        tech_summary = f"Module breakdown: Unknown (Skills listed: {', '.join(skills) if skills else 'Unknown'})."

    # ------------------------------------------------------------------
    # E. SCOPE CREEP RISK
    # ------------------------------------------------------------------
    orig_budget = float(project.get("original_budget", client_budget) or 0)
    budget_growth_pct = ((client_budget - orig_budget) / orig_budget * 100.0) if orig_budget > 0 else 0.0
    total_props = len(proposals)
    pending_props = [p for p in proposals if p.get("status") == "pending_approval"]
    mod_req_props = [p for p in proposals if p.get("status") == "modification_requested"]
    approved_props = [p for p in proposals if p.get("status") == "approved"]

    scope_score = min(
        100.0,
        round(
            min(35.0, max(0.0, budget_growth_pct * 0.8))
            + (25.0 if total_props >= 3 else (15.0 if total_props == 2 else 0.0))
            + min(30.0, (len(pending_props) + len(mod_req_props)) * 12.0)
            + (15.0 if len(versions) >= 3 else 0.0),
            1,
        ),
    )
    if total_props >= 2 or budget_growth_pct >= 15.0 or mod_req_props:
        sev = "High" if (total_props >= 3 or budget_growth_pct >= 25.0) else "Medium"
        add_factor(
            "scope_creep_expansion",
            "Repeated Scope Changes & Expansion Pressure",
            "Scope Creep Risk",
            sev,
            scope_score,
            f"{total_props} feature proposal(s) ({len(approved_props)} approved, {len(pending_props)} pending, {len(mod_req_props)} modification requested); Budget growth: +{budget_growth_pct:.1f}% across {len(versions)} scope version(s).",
            "Frequent post-baseline feature proposals or requirement revisions indicate evolving scope beyond Version 1.",
            "Continuous additions expand testing surface, push deadlines, and strain team capacity.",
            "Bundle non-critical feature requests into a structured Phase 2 Change Order and freeze current sprint scope.",
        )
    scope_data_status = "observed"
    scope_summary = f"{total_props} proposal(s), {len(versions)} scope version(s), +{budget_growth_pct:.1f}% budget expansion."

    # ------------------------------------------------------------------
    # F. COMMUNICATION RISK
    # ------------------------------------------------------------------
    aged_clars = [c for c in pending_clars if _age_days(c.get("created_at")) >= 2]
    aged_props = [p for p in pending_props if _age_days(p.get("updated_at")) >= 2]
    awaiting_initial = 1 if init_scope_status == "pending_client_approval" else 0

    comm_score = min(
        100.0,
        round(
            len(pending_clars) * 14.0
            + len(aged_clars) * 8.0
            + len(pending_props) * 12.0
            + len(aged_props) * 8.0
            + len(mod_req_props) * 10.0
            + awaiting_initial * 15.0,
            1,
        ),
    )
    if comm_score >= 30.0:
        add_factor(
            "delayed_client_approvals",
            "Pending Approvals & Communication Bottlenecks",
            "Communication Risk",
            "High" if comm_score >= 60 else "Medium",
            comm_score,
            f"{len(pending_clars)} pending clarification(s), {len(pending_props)} pending proposal approval(s), initial scope status: '{init_scope_status}'.",
            "Key client decisions or clarification responses are pending, blocking confident execution.",
            "Waiting on feedback compresses remaining build time or causes assumptions to harden into code.",
            "Follow up with the client to resolve pending clarifications and record formal approval decisions.",
        )
    comm_data_status = "observed"
    comm_summary = f"{len(pending_clars)} pending clarifications, {len(pending_props)} awaiting proposal decision."

    # ------------------------------------------------------------------
    # G. DELIVERY RISK
    # ------------------------------------------------------------------
    deliv_total = len(deliverables)
    deliv_done = sum(1 for d in deliverables if d.get("is_completed") or d.get("status") == "completed")
    if deliv_total == 0:
        delivery_data_status = "Unknown"
        delivery_score = 45.0 if project.get("status") == "active" else 25.0
        if project.get("status") == "active":
            add_factor(
                "no_tracked_deliverables",
                "Active Project Has No Tracked Deliverables",
                "Delivery Risk",
                "Medium",
                delivery_score,
                "Deliverables Checklist: Unknown (0 deliverables tracked) while project is active.",
                "No concrete deliverables are tracked to verify completion progress.",
                "Makes milestone progress invisible and risks missed handover items.",
                "Populate the Deliverables Checklist from the Project Brief and track item statuses.",
            )
        delivery_summary = "Deliverables Checklist: Unknown (0 items)."
    else:
        delivery_data_status = "observed"
        incomplete_cnt = deliv_total - deliv_done
        incomplete_ratio = incomplete_cnt / deliv_total
        pressure = 0.0
        if remaining_days is not None and incomplete_cnt > 0 and not is_finished:
            if remaining_days < 0:
                pressure = 40.0
            elif remaining_days <= 3:
                pressure = 25.0
            elif remaining_days <= 7 and incomplete_ratio > 0.5:
                pressure = 15.0
        delivery_score = min(100.0, round(incomplete_ratio * 55.0 + pressure, 1))
        if incomplete_cnt > 0 and (delivery_score >= 45.0 or (remaining_days is not None and remaining_days <= 5)):
            add_factor(
                "incomplete_deliverables",
                "Incomplete Deliverables Near Target Timeline",
                "Delivery Risk",
                "High" if delivery_score >= 60 else "Medium",
                delivery_score,
                f"{deliv_done}/{deliv_total} deliverables completed ({incomplete_cnt} pending/in-progress).",
                "A significant portion of confirmed deliverables remains incomplete.",
                "Compressed QA testing and last-minute integration defects before launch.",
                "Prioritize critical-path deliverables, update task statuses daily, and complete QA testing before deployment.",
            )
        delivery_summary = f"{deliv_done}/{deliv_total} deliverables completed."

    # ------------------------------------------------------------------
    # Insufficient Project Data Check (Scenario 9)
    # ------------------------------------------------------------------
    unknown_count = sum(1 for v in data_completeness.values() if v == "Unknown")
    if unknown_count >= 3:
        add_factor(
            "insufficient_project_data",
            "Insufficient Project Data for Full Risk Certainty",
            "Requirement Risk",
            "Medium",
            45.0,
            f"{unknown_count} core signals marked Unknown (Brief: {data_completeness['project_brief']}, Estimate: {data_completeness['feasibility_estimate']}, Deliverables: {data_completeness['deliverables']}).",
            "Key planning artifacts (Project Brief, Feasibility Estimate, or Deliverables) have not been created yet.",
            "Hidden complexity, missing requirements, or budget shortfalls cannot be ruled out while data is Unknown.",
            "Generate the AI Project Brief, run the Budget & Effort Estimator, and confirm Deliverables.",
        )

    # Apply mitigation credit ONLY when user explicitly resolved a factor in project_risk_actions
    resolved_by_user_keys = {
        k for k, a in actions_map.items() if a.get("status") == "resolved"
    }

    # Build 7 Category Score Items
    raw_categories = [
        ("budget", "Budget Risk", budget_score, float(weights["budget_weight"]), budget_data_status, budget_summary),
        ("deadline", "Deadline Risk", deadline_score, float(weights["deadline_weight"]), deadline_data_status, deadline_summary),
        ("requirement", "Requirement Risk", req_score, float(weights["requirement_weight"]), req_data_status, req_summary),
        ("technical", "Technical Risk", tech_score, float(weights["technical_weight"]), tech_data_status, tech_summary),
        ("scope_creep", "Scope Creep Risk", scope_score, float(weights["scope_creep_weight"]), scope_data_status, scope_summary),
        ("communication", "Communication Risk", comm_score, float(weights["communication_weight"]), comm_data_status, comm_summary),
        ("delivery", "Delivery Risk", delivery_score, float(weights["delivery_weight"]), delivery_data_status, delivery_summary),
    ]

    # Check if user explicitly resolved factors in a category -> transparent mitigation adjustment (max -20 pts per resolved factor in that category, never below 5)
    resolved_counts_by_cat: Dict[str, int] = {}
    for rf in risk_factors:
        if rf["risk_key"] in resolved_by_user_keys:
            resolved_counts_by_cat[rf["category"]] = resolved_counts_by_cat.get(rf["category"], 0) + 1

    total_weight = sum(item[3] for item in raw_categories) or 100.0
    category_scores: List[Dict[str, Any]] = []
    overall_score = 0.0

    for key, label, raw_sc, w, d_status, summary in raw_categories:
        mitigation = resolved_counts_by_cat.get(label, 0) * 15.0
        adjusted_sc = max(5.0, round(raw_sc - mitigation, 1)) if mitigation > 0 and raw_sc > 5.0 else round(raw_sc, 1)
        weighted_contrib = round((adjusted_sc * w) / total_weight, 2)
        overall_score += weighted_contrib
        category_scores.append(
            {
                "key": key,
                "label": label,
                "score": adjusted_sc,
                "weight": w,
                "weighted_contribution": weighted_contrib,
                "severity": _score_to_severity(adjusted_sc),
                "data_status": d_status,
                "summary": summary,
            }
        )

    overall_score = min(100.0, max(0.0, round(overall_score, 1)))
    risk_category = _overall_to_category(overall_score)

    # Sort risk factors by severity descending
    risk_factors.sort(key=lambda r: (SEVERITY_ORDER.get(r["severity"], 0), r["score_impact"]), reverse=True)

    # Recommendations sorted by severity
    recommendations: List[Dict[str, Any]] = [
        {
            "risk_key": rf["risk_key"],
            "title": rf["title"],
            "severity": rf["severity"],
            "category": rf["category"],
            "action_text": rf["prevention"],
            "action_status": rf["action_status"],
        }
        for rf in risk_factors
    ]

    # Risk History Diff vs Previous Assessment
    previous_score: Optional[float] = None
    score_delta: Optional[float] = None
    trend = "initial"
    newly_identified: List[str] = []
    resolved_risks: List[str] = []
    severity_changes: List[Dict[str, Any]] = []

    current_keys_map = {rf["risk_key"]: rf for rf in risk_factors}
    if previous_assessment:
        previous_score = float(previous_assessment.get("overall_score", 0))
        score_delta = round(overall_score - previous_score, 1)
        if score_delta <= -2.0:
            trend = "improving"
        elif score_delta >= 2.0:
            trend = "worsening"
        else:
            trend = "stable"

        prev_factors = previous_assessment.get("risk_factors") or []
        prev_map = {rf["risk_key"]: rf for rf in prev_factors}

        for k, rf in current_keys_map.items():
            if k not in prev_map:
                newly_identified.append(rf["title"])
            else:
                prev_sev = prev_map[k].get("severity")
                if prev_sev and prev_sev != rf["severity"]:
                    severity_changes.append(
                        {
                            "risk_key": k,
                            "title": rf["title"],
                            "previous_severity": prev_sev,
                            "current_severity": rf["severity"],
                        }
                    )
        for k, pf in prev_map.items():
            # Resolved either because underlying DB condition disappeared OR user explicitly resolved it
            if k not in current_keys_map or (
                pf.get("action_status") != "resolved" and current_keys_map[k].get("action_status") == "resolved"
            ):
                resolved_risks.append(pf["title"])
    else:
        newly_identified = [rf["title"] for rf in risk_factors]
        resolved_risks = [rf["title"] for rf in risk_factors if rf["action_status"] == "resolved"]

    # Deterministic Summary + Optional AI Contextual Enrichment (avoid unnecessary LLM calls)
    unresolved_high = [rf for rf in risk_factors if rf["action_status"] != "resolved" and rf["severity"] in ("Critical", "High")]
    if not risk_factors:
        deterministic_summary = (
            f"{project.get('name')} currently scores {overall_score}/100 ({risk_category}) with no major risk signals triggered across observed project data."
        )
    else:
        top_titles = ", ".join(rf["title"] for rf in risk_factors[:3])
        deterministic_summary = (
            f"{project.get('name')} carries a {risk_category} rating ({overall_score}/100) with {len(unresolved_high)} unresolved high/critical risk(s). "
            f"Primary drivers: {top_titles}."
        )

    ai_summary = deterministic_summary
    ai_mode = "rule_based"
    ai_model = "briefready-risk-v1"
    ai_notice = "Evaluated deterministically from live MongoDB project signals using configurable weighted risk rules."

    use_live = (
        use_ai_explanation
        and settings.ai_mode not in ("rule_based", "demo")
        and (bool(settings.openai_api_key) or bool(settings.gemini_api_key))
    )
    if use_live and risk_factors:
        try:
            prompt_data = {
                "project_name": project.get("name"),
                "overall_score": overall_score,
                "risk_category": risk_category,
                "data_completeness": data_completeness,
                "category_scores": [{"label": c["label"], "score": c["score"], "summary": c["summary"]} for c in category_scores],
                "risk_factors": [
                    {"risk_key": rf["risk_key"], "title": rf["title"], "severity": rf["severity"], "actual_data": rf["actual_data"]}
                    for rf in risk_factors[:6]
                ],
            }
            user_prompt = f"Project Risk Signals:\n{json.dumps(prompt_data, indent=2)}"
            if settings.openai_api_key:
                llm_json, model_name = await _call_openai_json(RISK_SUMMARY_PROMPT, user_prompt)
            else:
                llm_json, model_name = await _call_gemini_json(RISK_SUMMARY_PROMPT, user_prompt)
            if isinstance(llm_json.get("ai_summary"), str) and llm_json["ai_summary"].strip():
                ai_summary = llm_json["ai_summary"].strip()
            enhancements = llm_json.get("factor_enhancements") or {}
            if isinstance(enhancements, dict):
                for rf in risk_factors:
                    enh = enhancements.get(rf["risk_key"])
                    if isinstance(enh, dict):
                        if enh.get("reason"):
                            rf["reason"] = str(enh["reason"]).strip()
                        if enh.get("consequence"):
                            rf["consequence"] = str(enh["consequence"]).strip()
                        if enh.get("prevention"):
                            rf["prevention"] = str(enh["prevention"]).strip()
            ai_mode = "live_llm"
            ai_model = model_name
            ai_notice = f"Deterministic Weighted Risk Engine + Live LLM ({model_name}) contextual explanations."
        except Exception as exc:
            ai_notice = f"Deterministic Risk Engine used; external LLM unavailable ({type(exc).__name__})."

    assessment_doc = {
        "id": new_id(),
        "project_id": project_id,
        "project_name": project.get("name", ""),
        "overall_score": overall_score,
        "previous_score": previous_score,
        "score_delta": score_delta,
        "trend": trend,
        "risk_category": risk_category,
        "ai_mode": ai_mode,
        "ai_model": ai_model,
        "ai_notice": ai_notice,
        "disclaimer": "Heuristic project risk indicator computed from observed BriefReady project signals — not a statistically validated failure probability.",
        "category_scores": category_scores,
        "risk_factors": risk_factors,
        "recommendations": recommendations,
        "ai_summary": ai_summary,
        "newly_identified_risks": newly_identified,
        "resolved_risks": resolved_risks,
        "severity_changes": severity_changes,
        "data_completeness": data_completeness,
        "weights_used": weights,
        "created_by_id": current_user["id"],
        "created_by_name": current_user["name"],
        "created_at": now,
    }

    await db.project_risk_assessments.insert_one(dict(assessment_doc))
    assessment_doc.pop("_id", None)
    return assessment_doc


async def trigger_deterministic_risk_refresh(
    db: AsyncIOMotorDatabase,
    *,
    project_id: str,
    current_user: Dict[str, Any],
    broadcast: bool = True,
) -> Optional[Dict[str, Any]]:
    """Recalculates project risk deterministically (zero LLM API calls) only if
    this project already has at least one risk assessment recorded."""
    assessments_coll = getattr(db, "project_risk_assessments", None)
    if assessments_coll is None:
        return None
    existing_count = await assessments_coll.count_documents({"project_id": project_id})
    if existing_count == 0:
        return None
    project = await db.projects.find_one({"id": project_id}, {"_id": 0})
    if not project:
        return None
    assessment = await generate_risk_assessment(
        db,
        project=project,
        current_user=current_user,
        use_ai_explanation=False,
    )
    if broadcast and assessment:
        from .ws_manager import ws_manager

        await ws_manager.broadcast_project_event(
            db,
            project=project,
            event="risk_updated",
            actor=current_user,
            title=f"Risk Score Updated: {assessment['overall_score']}/100 ({assessment['risk_category']})",
            message=f"Project risk recalculated for {project.get('name', 'project')}.",
            link=f"/projects/{project_id}/risks",
            data={
                "assessment_id": assessment["id"],
                "overall_score": assessment["overall_score"],
                "risk_category": assessment["risk_category"],
            },
        )
    return assessment

