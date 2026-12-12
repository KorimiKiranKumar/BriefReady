import json
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from motor.motor_asyncio import AsyncIOMotorDatabase
from ..config import settings
from .ai_service import _call_gemini_json, _call_openai_json
from .auth_service import new_id, utc_now_iso
from .scope_service import add_days_to_date

COMPLEXITY_MULTIPLIERS: Dict[str, float] = {
    "Low": 1.0,
    "Medium": 1.2,
    "High": 1.45,
}

RATE_ROLE_LABELS: Dict[str, str] = {
    "frontend_rate": "Frontend Engineering",
    "backend_rate": "Backend Engineering",
    "database_rate": "Database Architecture",
    "integration_rate": "API & Payment Integration",
    "ui_ux_rate": "UI/UX & Responsive Design",
    "qa_devops_rate": "QA Testing & Deployment",
}

ESTIMATION_INSIGHT_PROMPT = """You are BriefReady AI, a senior software estimation reviewer.
Given deterministic project module estimates, missing requirements, budget variance, and timeline metrics, provide concise explanatory insights.
Return STRICT JSON:
{
  "why_insights": [
    {
      "factor_name": "string",
      "reason": "string explaining why this requirement or gap affects effort/budget",
      "affected_module": "string"
    }
  ],
  "recommendations": ["actionable recommendation string"]
}
CRITICAL RULES:
1. Do NOT invent or alter numerical costs, hourly rates, or hours.
2. Focus on explaining technical trade-offs, unclear scope risks, and practical phased-delivery advice.
3. Keep 2 to 4 why_insights and 3 to 5 recommendations."""


def default_hourly_rates_for_currency(currency: str = "₹") -> Dict[str, float]:
    """Return sensible default hourly rates keyed by currency symbol."""
    cur = (currency or "₹").strip()
    if cur in ("$", "€", "£"):
        return {
            "frontend_rate": 35.0,
            "backend_rate": 42.0,
            "database_rate": 38.0,
            "integration_rate": 45.0,
            "ui_ux_rate": 30.0,
            "qa_devops_rate": 28.0,
        }
    return {
        "frontend_rate": 600.0,
        "backend_rate": 700.0,
        "database_rate": 650.0,
        "integration_rate": 800.0,
        "ui_ux_rate": 550.0,
        "qa_devops_rate": 500.0,
    }


async def get_effective_estimation_config(
    db: AsyncIOMotorDatabase,
    *,
    project_id: Optional[str] = None,
    currency: str = "₹",
) -> Dict[str, Any]:
    """Load project-specific config, falling back to global config or currency defaults."""
    now = utc_now_iso()
    if project_id:
        proj_cfg = await db.estimation_configs.find_one({"scope_key": f"project:{project_id}"}, {"_id": 0})
        if proj_cfg:
            return proj_cfg

    global_cfg = await db.estimation_configs.find_one({"scope_key": "global"}, {"_id": 0})
    if global_cfg and (not currency or global_cfg.get("currency") == currency):
        return global_cfg

    return {
        "id": new_id(),
        "scope_key": f"project:{project_id}" if project_id else "global",
        "project_id": project_id,
        "currency": currency or "₹",
        "hourly_rates": default_hourly_rates_for_currency(currency),
        "hours_per_working_day": 6.0,
        "parallel_team_factor": 1.25,
        "contingency_percent": 10.0,
        "is_custom": False,
        "updated_by": None,
        "updated_at": now,
    }


def _detect_project_type(text: str, project: Dict[str, Any]) -> str:
    lower = f"{project.get('name', '')} {project.get('description', '')} {text}".lower()
    if any(k in lower for k in ["e-commerce", "ecommerce", "online store", "shopping cart", "storefront", "shop"]):
        return "E-Commerce Web Platform"
    if any(k in lower for k in ["booking", "appointment", "reservation", "scheduling"]):
        return "Booking & Scheduling Platform"
    if any(k in lower for k in ["saas", "dashboard", "analytics", "crm", "erp", "portal"]):
        return "SaaS / Operations Web Application"
    if any(k in lower for k in ["blog", "news", "portfolio", "cms", "magazine"]):
        return "Content & Marketing Website"
    return "Custom Full-Stack Web Application"


def _complexity_rank(level: str) -> int:
    return {"Low": 1, "Medium": 2, "High": 3}.get(level, 1)


def _max_complexity(levels: List[str]) -> str:
    if not levels:
        return "Low"
    best = max(levels, key=_complexity_rank)
    return best if best in ("Low", "Medium", "High") else "Low"


def _extract_modules_and_gaps(
    *,
    project: Dict[str, Any],
    brief_doc: Optional[Dict[str, Any]],
    source_request: Optional[Dict[str, Any]],
    deliverables: List[Dict[str, Any]],
    custom_requirements_text: Optional[str],
    confirmed_optional_modules: List[str],
) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]], int]:
    """
    Deterministically derive required modules, complexity levels, and missing requirements
    without silently adding unconfirmed optional modules into official scope estimates.
    """
    curr_brief = (brief_doc or {}).get("current_brief", {})
    confirmed_reqs = curr_brief.get("confirmed_requirements") or []
    unclear_reqs = curr_brief.get("unclear_requirements") or []
    brief_missing = curr_brief.get("missing_information") or []
    raw_text = (
        custom_requirements_text
        or (brief_doc or {}).get("raw_client_request")
        or (source_request or {}).get("detailed_requirements")
        or ""
    )

    combined_parts = [
        project.get("name", ""),
        project.get("description", ""),
        raw_text,
        " ".join(confirmed_reqs),
        " ".join(d.get("title", "") for d in deliverables),
        " ".join((source_request or {}).get("expected_deliverables") or []),
    ]
    combined = " ".join(p for p in combined_parts if p).lower()
    project_type = _detect_project_type(combined, project)
    confirmed_opt_set = {m.strip() for m in (confirmed_optional_modules or []) if m.strip()}

    modules: List[Dict[str, Any]] = []

    def add_mod(
        key: str,
        name: str,
        category: str,
        complexity: str,
        base_hours: float,
        rate_role: str,
        skills: List[str],
        reason: str,
        is_opt: bool = False,
    ) -> None:
        modules.append(
            {
                "module_key": key,
                "module_name": name,
                "category": category,
                "complexity": complexity,
                "base_hours": base_hours,
                "rate_role": rate_role,
                "required_skills": skills,
                "reason": reason,
                "is_optional_confirmed": is_opt,
            }
        )

    # 1. Core Architecture (always needed)
    is_ecommerce = "e-commerce" in project_type.lower() or any(
        k in combined for k in ["e-commerce", "ecommerce", "shopping cart", "storefront", "products"]
    )
    add_mod(
        "core_architecture",
        "Core Application Architecture & Routing",
        "Architecture",
        "Medium" if is_ecommerce or len(confirmed_reqs) >= 5 else "Low",
        6.0,
        "backend_rate",
        ["System Design", "REST API", "Routing"],
        "Base frontend/backend project setup, routing shell, and API configuration.",
    )

    # 2. Public Marketing / Informational Pages
    if any(k in combined for k in ["home page", "homepage", "landing page", "about page", "about us", "contact page", "contact form"]):
        page_hits = sum(
            1 for k in ["home", "about", "contact", "landing"] if k in combined
        )
        comp = "Medium" if ("contact form" in combined or page_hits >= 3) else "Low"
        add_mod(
            "public_pages",
            "Storefront / Public Pages (Home, About, Contact)",
            "Frontend",
            comp,
            8.0 if page_hits >= 3 else 5.0,
            "frontend_rate",
            ["React", "Tailwind CSS", "Responsive UI"],
            f"Responsive layout and UI implementation across {max(page_hits, 1)} public informational page(s).",
        )

    # 3. Authentication & Role Management
    has_auth = any(k in combined for k in ["login", "register", "authentication", "sign up", "user account", "customer account", "rbac", "role"])
    has_multi_role = any(k in combined for k in ["admin", "rbac", "multi-user", "permission", "staff role", "manager"])
    if has_auth or "auth_rbac" in confirmed_opt_set:
        comp = "High" if (has_auth and has_multi_role) else ("Medium" if has_multi_role else "Low")
        add_mod(
            "auth_rbac",
            "Authentication & Role-Based Access Control",
            "Auth & Security",
            comp,
            10.0 if comp == "High" else 8.0,
            "backend_rate",
            ["JWT", "bcrypt", "RBAC"],
            "Multi-role authorization and protected session handling."
            if has_multi_role
            else "Standard user registration, login, password hashing, and session tokens.",
            is_opt="auth_rbac" in confirmed_opt_set and not has_auth,
        )

    # 4. Product Catalog & Display
    if any(k in combined for k in ["product display", "product catalog", "product listing", "products", "catalog", "storefront"]):
        detail_or_variants = any(k in combined for k in ["detail page", "variant", "size", "color", "sku", "inventory", "category"])
        comp = "High" if ("inventory" in combined and "variant" in combined) else "Medium"
        add_mod(
            "product_catalog",
            "Product Management & Catalog Display",
            "E-Commerce Core",
            comp,
            10.0 if detail_or_variants else 8.0,
            "frontend_rate",
            ["React", "State Management", "API Integration"],
            "Dynamic product listing cards, pricing display, and catalog data rendering.",
        )

    # 5. Shopping Cart & Checkout Flow
    has_cart = any(k in combined for k in ["shopping cart", "cart", "add to cart", "checkout", "place order", "order summary"])
    if has_cart:
        has_checkout = "checkout" in combined or "place order" in combined
        comp = "High" if has_checkout else "Medium"
        add_mod(
            "shopping_cart",
            "Shopping Cart & Order Flow",
            "E-Commerce Core",
            comp,
            12.0 if has_checkout else 9.0,
            "frontend_rate",
            ["React", "Cart State", "Order Validation"],
            "Add-to-cart, quantity controls, item removal, subtotal calculation, and order summary flow.",
        )

    # 6. Payment Gateway Integration (Only if explicitly requested OR confirmed by user)
    has_payment = any(
        k in combined
        for k in ["razorpay", "stripe", "paypal", "payu", "cashfree", "phonepe", "paytm", "payment gateway", "pay online"]
    )
    if has_payment or "payment_gateway" in confirmed_opt_set:
        add_mod(
            "payment_gateway",
            "Payment Gateway Integration & Webhooks",
            "Integration",
            "High",
            12.0,
            "integration_rate",
            ["Payment SDK", "Webhook Verification", "Security"],
            "Secure payment order creation, signature verification, webhook callbacks, and failure handling.",
            is_opt="payment_gateway" in confirmed_opt_set and not has_payment,
        )

    # 7. Shipping & Order Tracking Integration (Only if requested OR confirmed)
    has_shipping = any(
        k in combined
        for k in ["shiprocket", "delhivery", "fedex", "dhl", "shipping api", "delivery integration", "order tracking"]
    )
    if has_shipping or "shipping_tracking" in confirmed_opt_set:
        add_mod(
            "shipping_tracking",
            "Shipping Partner API & Order Tracking",
            "Integration",
            "High",
            10.0,
            "integration_rate",
            ["Courier APIs", "Order Lifecycle", "Webhooks"],
            "Shipping rate/zone calculation, carrier dispatch integration, and customer order tracking.",
            is_opt="shipping_tracking" in confirmed_opt_set and not has_shipping,
        )

    # 8. Admin Dashboard (Only if requested OR confirmed)
    has_admin = any(k in combined for k in ["admin dashboard", "admin panel", "manage products", "admin"])
    if has_admin or "admin_dashboard" in confirmed_opt_set:
        add_mod(
            "admin_dashboard",
            "Admin Dashboard & Operations Portal",
            "Admin",
            "Medium" if not has_multi_role else "High",
            10.0,
            "frontend_rate",
            ["React", "CRUD Tables", "Role Guards"],
            "Protected management dashboard for catalog, orders, and operational workflows.",
            is_opt="admin_dashboard" in confirmed_opt_set and not has_admin,
        )

    # 9. Search & Filtering
    if any(k in combined for k in ["search", "filter", "sort"]) or "search_filtering" in confirmed_opt_set:
        add_mod(
            "search_filtering",
            "Search & Attribute Filtering",
            "Discovery",
            "Medium" if is_ecommerce else "Low",
            6.0,
            "frontend_rate",
            ["Query Filtering", "Indexing", "UI Controls"],
            "Keyword search, category/price filtering, and indexed backend query support.",
            is_opt="search_filtering" in confirmed_opt_set and not any(k in combined for k in ["search", "filter"]),
        )

    # 10. Booking / Scheduling
    if any(k in combined for k in ["booking", "appointment", "schedule", "reservation"]):
        add_mod(
            "booking_scheduling",
            "Booking & Scheduling Engine",
            "Core Feature",
            "Medium",
            10.0,
            "backend_rate",
            ["Calendar Logic", "Conflict Checks", "Notifications"],
            "Slot availability validation, booking state management, and confirmation workflows.",
        )

    # 11. Blog / CMS
    if any(k in combined for k in ["blog", "articles", "news", "cms"]):
        add_mod(
            "blog_cms",
            "Blog & Content Listing Module",
            "Content",
            "Low",
            6.0,
            "frontend_rate",
            ["Content Views", "Rich Text", "SEO"],
            "Article listing, detail pages, and structured content rendering.",
        )

    # 12. Third-Party Email / Notification Service (Only if requested OR confirmed)
    has_email = any(k in combined for k in ["smtp", "sendgrid", "ses", "mailgun", "resend", "email notification", "transactional email"])
    if has_email or "email_notifications" in confirmed_opt_set:
        add_mod(
            "email_notifications",
            "Automated Email & Notification Service",
            "Integration",
            "Medium",
            6.0,
            "integration_rate",
            ["SMTP / Email API", "Templates", "Event Triggers"],
            "Transactional email triggers for customer inquiries, order updates, and alerts.",
            is_opt="email_notifications" in confirmed_opt_set and not has_email,
        )

    # 13. UI/UX & Mobile Responsiveness
    if any(k in combined for k in ["mobile", "responsive", "tablet", "ui", "ux", "design"]):
        add_mod(
            "responsive_ui",
            "Responsive Mobile UI/UX Refinement",
            "Frontend",
            "Medium" if len(modules) >= 4 else "Low",
            6.0,
            "ui_ux_rate",
            ["Tailwind CSS", "Mobile Breakpoints", "Accessibility"],
            "Cross-viewport layout adaptation across mobile, tablet, and desktop breakpoints.",
        )

    # 14. Database Layer (always included, scaled to active features)
    db_comp = "High" if len(modules) >= 7 else ("Medium" if len(modules) >= 4 else "Low")
    add_mod(
        "database_layer",
        "Database Schema, Models & Indexing",
        "Database",
        db_comp,
        6.0 if db_comp == "Low" else 8.0,
        "database_rate",
        ["MongoDB", "Schema Design", "Query Indexing"],
        f"Data modeling, validation schemas, and collection indexes supporting {len(modules)} functional modules.",
    )

    # 15. Testing, Debugging & Deployment (always included)
    unclear_count = len([u for u in unclear_reqs if "no ambiguous phrases" not in u.lower()])
    qa_comp = "High" if (len(modules) >= 8 or unclear_count >= 3) else ("Medium" if len(modules) >= 4 else "Low")
    add_mod(
        "qa_testing",
        "Testing, Debugging & End-to-End QA",
        "QA & Delivery",
        qa_comp,
        6.0 if qa_comp == "Low" else 8.0,
        "qa_devops_rate",
        ["Integration Testing", "API Validation", "Cross-Browser QA"],
        "Functional verification, edge-case debugging, and responsive regression testing.",
    )

    deploy_comp = "Medium" if (has_payment or has_shipping or "aws" in combined) else "Low"
    add_mod(
        "deployment_setup",
        "Deployment, Env Configuration & Launch Setup",
        "QA & Delivery",
        deploy_comp,
        4.0,
        "qa_devops_rate",
        ["CI/CD", "SSL/CORS", "Environment Config"],
        "Production environment configuration, CORS/TLS setup, and launch verification.",
    )

    # Missing Requirements Detection (NEVER silently added to official estimate)
    missing_findings: List[Dict[str, Any]] = []

    def add_missing(
        title: str,
        severity: str,
        impact: str,
        pot_hours: float,
        rate_role: str,
        module_key: Optional[str] = None,
    ) -> None:
        if module_key and module_key in confirmed_opt_set:
            return
        missing_findings.append(
            {
                "title": title,
                "severity": severity,
                "impact_explanation": impact,
                "potential_additional_hours": pot_hours,
                "rate_role": rate_role,
                "suggested_module_key": module_key,
            }
        )

    if is_ecommerce:
        if not has_payment:
            add_missing(
                "Payment gateway integration not specified (e.g., Razorpay, Stripe, PayPal, or COD)",
                "Critical",
                "Online payment checkout requires gateway SDK integration, webhook verification, and security testing.",
                17.4,
                "integration_rate",
                "payment_gateway",
            )
        if not has_shipping:
            add_missing(
                "Shipping API and order tracking workflow not specified",
                "Important",
                "Courier APIs, delivery rate rules, and shipment tracking add substantial backend integration effort.",
                14.5,
                "integration_rate",
                "shipping_tracking",
            )
        if not any(k in combined for k in ["variant", "size", "color", "sku", "inventory", "stock"]):
            add_missing(
                "Product inventory & variant management (SKUs, sizes, colors, stock limits) not specified",
                "Important",
                "Stock reservation and product variant matrices expand catalog database and cart validation effort.",
                8.0,
                "backend_rate",
                None,
            )
        if not has_admin:
            add_missing(
                "Admin dashboard requirements unclear or omitted",
                "Important",
                "Without an admin portal, catalog and order status updates require direct database edits.",
                12.0,
                "frontend_rate",
                "admin_dashboard",
            )
    if not has_auth:
        add_missing(
            "User authentication & customer account requirements not specified",
            "Optional",
            "Adding login, registration, and order history requires auth endpoints and protected routes.",
            8.0,
            "backend_rate",
            "auth_rbac",
        )
    if not has_email:
        add_missing(
            "Transactional email notification provider (SMTP / SendGrid / Resend) not specified",
            "Optional",
            "Automated order confirmations and inquiry alerts require external email API setup and templates.",
            7.2,
            "integration_rate",
            "email_notifications",
        )
    if not any(k in combined for k in ["search", "filter"]):
        add_missing(
            "Product/content search and filtering criteria not specified",
            "Optional",
            "Keyword search and multi-attribute filters add frontend UI and indexed backend query logic.",
            7.2,
            "frontend_rate",
            "search_filtering",
        )
    if not any(k in combined for k in ["domain", "hosting", "deploy", "ssl", "https", "security"]):
        add_missing(
            "Hosting, domain ownership, and security compliance expectations not specified",
            "Important",
            "Custom cloud hosting, SSL hardening, and rate limiting add DevOps setup and security review time.",
            4.0,
            "qa_devops_rate",
            None,
        )

    uncertainty_count = unclear_count + len([m for m in missing_findings if m["severity"] == "Critical"]) + len(brief_missing) // 4
    return project_type, modules, missing_findings, uncertainty_count


def _build_rule_based_why_and_recommendations(
    *,
    modules: List[Dict[str, Any]],
    missing_findings: List[Dict[str, Any]],
    budget_variance: Dict[str, Any],
    timeline: Dict[str, Any],
    contingency_amount: float,
    contingency_percent: float,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Build transparent 'Why This Budget?' calculated factors and actionable recommendations."""
    why_factors: List[Dict[str, Any]] = []

    sorted_mods = sorted(modules, key=lambda m: m["estimated_cost"], reverse=True)
    for mod in sorted_mods[:5]:
        why_factors.append(
            {
                "factor_name": f"{mod['module_name']} ({mod['complexity']} Complexity)",
                "source_type": "calculated",
                "reason": mod["reason"],
                "affected_module": mod["module_name"],
                "additional_hours": mod["estimated_hours"],
                "additional_cost": mod["estimated_cost"],
            }
        )

    if contingency_amount > 0:
        why_factors.append(
            {
                "factor_name": f"Scope Uncertainty & Contingency Buffer ({contingency_percent:.0f}%)",
                "source_type": "calculated",
                "reason": "Reserved separately for requirement ambiguities, missing specifications, and integration edge cases.",
                "affected_module": "All Modules",
                "additional_hours": 0.0,
                "additional_cost": contingency_amount,
            }
        )

    recommendations: List[str] = []
    if budget_variance["status"] == "UNDER-SCOPED":
        recommendations.append(
            "Client budget is below the minimum estimated cost range: prioritize an MVP Phase 1 scope or adjust project budget before locking Version 1."
        )
    elif budget_variance["status"] == "ALIGNED":
        recommendations.append(
            "Client budget aligns with the estimated cost range; lock confirmed deliverables in Version 1 and route any extra features through Feature Proposals."
        )
    else:
        recommendations.append(
            "Client budget comfortably covers the estimated scope, leaving room for thorough QA or optional enhancements."
        )

    critical_missing = [m for m in missing_findings if m["severity"] == "Critical"]
    if critical_missing:
        recommendations.append(
            f"Resolve {len(critical_missing)} critical missing requirement(s) (e.g., {critical_missing[0]['title']}) via Clarification Questions before development begins."
        )
    if timeline["status"] in ("UNREALISTIC", "TIGHT"):
        recommendations.extend(timeline.get("recommendations", [])[:2])
    recommendations.append(
        "Keep unconfirmed optional modules out of the initial baseline until the client explicitly confirms them."
    )
    return why_factors, recommendations


async def generate_project_estimate(
    db: AsyncIOMotorDatabase,
    *,
    project: Dict[str, Any],
    current_user: Dict[str, Any],
    custom_requirements_text: Optional[str] = None,
    confirmed_optional_modules: Optional[List[str]] = None,
    include_contingency: bool = True,
    override_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Generate, explain, and persist a reproducible Complexity, Effort & Budget Feasibility Estimate.
    Numerical effort, hourly rate, variance, and timeline math are strictly deterministic.
    """
    project_id = project["id"]
    currency = project.get("currency", "₹") or "₹"
    now = utc_now_iso()

    brief_doc = await db.project_briefs.find_one({"project_id": project_id}, {"_id": 0})
    source_request = None
    if project.get("request_id"):
        source_request = await db.project_requests.find_one(
            {"id": project["request_id"]}, {"_id": 0, "attachments.data_base64": 0}
        )
    deliverables = await db.deliverables.find({"project_id": project_id}, {"_id": 0}).to_list(length=500)

    saved_cfg = await get_effective_estimation_config(db, project_id=project_id, currency=currency)
    if override_config:
        cfg = {
            **saved_cfg,
            **override_config,
            "hourly_rates": {
                **saved_cfg.get("hourly_rates", default_hourly_rates_for_currency(currency)),
                **(override_config.get("hourly_rates") or {}),
            },
            "currency": currency,
        }
    else:
        cfg = saved_cfg

    hourly_rates = cfg.get("hourly_rates") or default_hourly_rates_for_currency(currency)
    hours_per_day = float(cfg.get("hours_per_working_day", 6.0) or 6.0)
    parallel_factor = float(cfg.get("parallel_team_factor", 1.25) or 1.25)
    base_contingency_pct = float(cfg.get("contingency_percent", 10.0) or 10.0)

    confirmed_opt = list(confirmed_optional_modules or [])
    project_type, raw_modules, raw_missing, uncertainty_count = _extract_modules_and_gaps(
        project=project,
        brief_doc=brief_doc,
        source_request=source_request,
        deliverables=deliverables,
        custom_requirements_text=custom_requirements_text,
        confirmed_optional_modules=confirmed_opt,
    )

    # Deterministic Module Hours & Cost Calculation
    computed_modules: List[Dict[str, Any]] = []
    base_hours_subtotal = 0.0
    total_hours = 0.0
    module_cost_subtotal = 0.0

    for mod in raw_modules:
        comp = mod["complexity"]
        mult = COMPLEXITY_MULTIPLIERS[comp]
        est_hours = round(float(mod["base_hours"]) * mult, 1)
        rate = float(hourly_rates.get(mod["rate_role"], 600.0))
        mod_cost = round(est_hours * rate, 2)

        base_hours_subtotal += float(mod["base_hours"])
        total_hours += est_hours
        module_cost_subtotal += mod_cost

        computed_modules.append(
            {
                "module_key": mod["module_key"],
                "module_name": mod["module_name"],
                "category": mod["category"],
                "complexity": comp,
                "base_hours": round(float(mod["base_hours"]), 1),
                "complexity_multiplier": mult,
                "estimated_hours": est_hours,
                "rate_role": RATE_ROLE_LABELS.get(mod["rate_role"], mod["rate_role"]),
                "hourly_rate": rate,
                "estimated_cost": mod_cost,
                "required_skills": mod["required_skills"],
                "reason": mod["reason"],
                "is_optional_confirmed": mod["is_optional_confirmed"],
            }
        )

    total_hours = round(total_hours, 1)
    base_hours_subtotal = round(base_hours_subtotal, 1)
    module_cost_subtotal = round(module_cost_subtotal, 2)

    # Contingency & Risk Allowance (shown separately)
    uncertainty_bonus_pct = 5.0 if uncertainty_count >= 2 else 0.0
    effective_contingency_pct = min(35.0, base_contingency_pct + uncertainty_bonus_pct) if include_contingency else 0.0
    contingency_amount = round(module_cost_subtotal * (effective_contingency_pct / 100.0), 2)
    contingency_reason = (
        f"Includes {base_contingency_pct:.0f}% base risk allowance"
        + (f" + {uncertainty_bonus_pct:.0f}% uncertainty buffer for unclear/missing requirements" if uncertainty_bonus_pct > 0 else "")
        + "."
        if include_contingency
        else "Contingency allowance disabled by user configuration."
    )

    estimated_midpoint = round(module_cost_subtotal + contingency_amount, 2)
    estimated_min = round(module_cost_subtotal * 0.92, 0)
    estimated_max = round((module_cost_subtotal + contingency_amount) * 1.12, 0)
    if estimated_min > estimated_midpoint:
        estimated_min = round(estimated_midpoint, 0)
    if estimated_max < estimated_midpoint:
        estimated_max = round(estimated_midpoint, 0)

    # Potential impact for missing findings
    missing_findings_out: List[Dict[str, Any]] = []
    for mf in raw_missing:
        rate = float(hourly_rates.get(mf["rate_role"], 600.0))
        pot_cost = round(float(mf["potential_additional_hours"]) * rate, 2)
        missing_findings_out.append(
            {
                "title": mf["title"],
                "severity": mf["severity"],
                "impact_explanation": mf["impact_explanation"],
                "potential_additional_hours": round(float(mf["potential_additional_hours"]), 1),
                "potential_additional_cost": pot_cost,
                "suggested_module_key": mf.get("suggested_module_key"),
            }
        )

    # Complexity Breakdown
    fe_levels = [m["complexity"] for m in computed_modules if m["category"] in ("Frontend", "E-Commerce Core", "Discovery")]
    be_levels = [m["complexity"] for m in computed_modules if m["category"] in ("Architecture", "Auth & Security", "Core Feature", "Admin")]
    db_levels = [m["complexity"] for m in computed_modules if m["category"] == "Database"]
    int_levels = [m["complexity"] for m in computed_modules if m["category"] == "Integration"]

    low_cnt = sum(1 for m in computed_modules if m["complexity"] == "Low")
    med_cnt = sum(1 for m in computed_modules if m["complexity"] == "Medium")
    high_cnt = sum(1 for m in computed_modules if m["complexity"] == "High")

    if high_cnt >= 2 or total_hours >= 75:
        overall_complexity = "High"
    elif med_cnt >= 3 or high_cnt == 1 or total_hours >= 42:
        overall_complexity = "Medium"
    else:
        overall_complexity = "Low"

    complexity_analysis = {
        "frontend_complexity": _max_complexity(fe_levels),
        "backend_complexity": _max_complexity(be_levels),
        "database_complexity": _max_complexity(db_levels),
        "integration_complexity": _max_complexity(int_levels),
        "low_modules_count": low_cnt,
        "medium_modules_count": med_cnt,
        "high_modules_count": high_cnt,
    }

    # Client Budget Variance Analysis (NEVER mutates project.budget)
    client_budget = float(project.get("budget", 0) or 0)
    diff_mid = round(client_budget - estimated_midpoint, 2)
    diff_min = round(client_budget - estimated_min, 2)
    variance_pct = round(((client_budget - estimated_midpoint) / estimated_midpoint) * 100, 1) if estimated_midpoint > 0 else 0.0

    if client_budget < estimated_min:
        variance_status = "UNDER-SCOPED"
        shortfall = estimated_min - client_budget
        variance_explanation = (
            f"Client budget ({currency}{client_budget:,.0f}) is {currency}{shortfall:,.0f} below the minimum "
            f"estimated cost ({currency}{estimated_min:,.0f}) required for {len(computed_modules)} modules ({total_hours} hrs). "
            f"Accepting at this budget without reducing scope or adjusting rate/timeline risks uncompensated work."
        )
    elif client_budget <= estimated_max:
        variance_status = "ALIGNED"
        variance_explanation = (
            f"Client budget ({currency}{client_budget:,.0f}) falls within the estimated feasible cost range "
            f"({currency}{estimated_min:,.0f} – {currency}{estimated_max:,.0f}) for {total_hours} engineering hours."
        )
    else:
        variance_status = "COMFORTABLE"
        surplus = client_budget - estimated_max
        variance_explanation = (
            f"Client budget ({currency}{client_budget:,.0f}) exceeds the upper estimate ({currency}{estimated_max:,.0f}) "
            f"by {currency}{surplus:,.0f}, providing healthy headroom for thorough QA and optional enhancements."
        )

    budget_variance = {
        "client_budget": client_budget,
        "estimated_min_cost": estimated_min,
        "estimated_max_cost": estimated_max,
        "estimated_midpoint_cost": estimated_midpoint,
        "budget_difference": diff_mid,
        "budget_difference_vs_min": diff_min,
        "variance_percent": variance_pct,
        "status": variance_status,
        "explanation": variance_explanation,
    }

    # Timeline Feasibility Analysis (working hours + parallel factor + calendar buffer, NEVER hours/24)
    effective_daily_capacity = max(2.0, hours_per_day * parallel_factor)
    est_working_days = max(1, math.ceil(total_hours / effective_daily_capacity))
    est_calendar_days = max(est_working_days, math.ceil(est_working_days * 1.25))
    req_days = int(project.get("duration_days", 0) or 0)
    req_deadline = project.get("deadline", "")
    today_iso = datetime.now(timezone.utc).date().isoformat()
    est_completion_date = add_days_to_date(today_iso, est_calendar_days)

    scheduling_risks: List[str] = []
    timeline_recs: List[str] = []

    if req_days <= 0:
        tl_status = "TIGHT"
        scheduling_risks.append("Requested project duration is missing or zero.")
        timeline_recs.append(f"Set a realistic target deadline allowing at least {est_calendar_days} calendar days.")
    elif req_days < est_working_days:
        tl_status = "UNREALISTIC"
        scheduling_risks.append(
            f"Requested {req_days} day(s) is shorter than the {est_working_days} pure engineering working days needed ({total_hours} hrs at {effective_daily_capacity:.1f} hrs/day effective capacity)."
        )
        scheduling_risks.append("Leaves zero margin for client clarification cycles, QA debugging, or deployment.")
        timeline_recs.append(f"Extend the deadline to at least {est_calendar_days} calendar days (target: {est_completion_date}).")
        timeline_recs.append("Alternatively, split non-essential features into a Phase 2 Feature Proposal.")
    elif req_days < est_calendar_days:
        tl_status = "TIGHT"
        scheduling_risks.append(
            f"Requested {req_days} day(s) covers core coding ({est_working_days} working days) but is tight against the recommended {est_calendar_days} calendar days including QA/review buffers."
        )
        timeline_recs.append("Confirm all unclear requirements and brand assets immediately to avoid review bottlenecks.")
    elif req_days <= math.ceil(est_calendar_days * 1.35):
        tl_status = "FEASIBLE"
        timeline_recs.append("Schedule is feasible with disciplined milestone tracking across deliverables.")
    else:
        tl_status = "COMFORTABLE"
        timeline_recs.append("Timeline provides comfortable capacity for iterative reviews and thorough QA.")

    timeline_feasibility = {
        "requested_deadline": req_deadline,
        "requested_duration_days": req_days,
        "estimated_working_days": est_working_days,
        "estimated_calendar_days": est_calendar_days,
        "estimated_completion_date": est_completion_date,
        "hours_per_day": hours_per_day,
        "parallel_team_factor": parallel_factor,
        "status": tl_status,
        "scheduling_risks": scheduling_risks,
        "recommendations": timeline_recs,
    }

    # Build Calculated "Why This Budget?" + Optional AI Insights
    why_factors, base_recs = _build_rule_based_why_and_recommendations(
        modules=computed_modules,
        missing_findings=missing_findings_out,
        budget_variance=budget_variance,
        timeline=timeline_feasibility,
        contingency_amount=contingency_amount,
        contingency_percent=effective_contingency_pct,
    )

    ai_mode = "rule_based"
    ai_model = "briefready-estimator-v1"
    ai_notice = "Calculated deterministically by BriefReady Cost Engine using configurable hourly rates; explanations generated with built-in rules."
    ai_recommendations = list(base_recs)

    use_live = settings.ai_mode not in ("rule_based", "demo") and (bool(settings.openai_api_key) or bool(settings.gemini_api_key))
    if use_live:
        prompt_payload = {
            "project_name": project.get("name"),
            "project_type": project_type,
            "overall_complexity": overall_complexity,
            "total_engineering_hours": total_hours,
            "estimated_range": f"{currency}{estimated_min:,.0f} - {currency}{estimated_max:,.0f}",
            "client_budget": f"{currency}{client_budget:,.0f}",
            "budget_variance_status": variance_status,
            "timeline_status": tl_status,
            "modules": [{"name": m["module_name"], "complexity": m["complexity"], "hours": m["estimated_hours"]} for m in computed_modules],
            "missing_requirements": [m["title"] for m in missing_findings_out],
        }
        try:
            user_prompt = f"Estimation Summary:\n{json.dumps(prompt_payload, indent=2)}"
            if settings.openai_api_key:
                llm_json, model_name = await _call_openai_json(ESTIMATION_INSIGHT_PROMPT, user_prompt)
            else:
                llm_json, model_name = await _call_gemini_json(ESTIMATION_INSIGHT_PROMPT, user_prompt)
            for ins in (llm_json.get("why_insights") or [])[:4]:
                if isinstance(ins, dict) and ins.get("factor_name") and ins.get("reason"):
                    why_factors.append(
                        {
                            "factor_name": str(ins["factor_name"]).strip(),
                            "source_type": "ai_insight",
                            "reason": str(ins["reason"]).strip(),
                            "affected_module": str(ins.get("affected_module") or "Project Scope").strip(),
                            "additional_hours": 0.0,
                            "additional_cost": 0.0,
                        }
                    )
            llm_recs = [str(r).strip() for r in (llm_json.get("recommendations") or []) if str(r).strip()]
            if llm_recs:
                ai_recommendations = llm_recs[:5]
            ai_mode = "live_llm"
            ai_model = model_name
            ai_notice = f"Deterministic Cost Engine + Live LLM ({model_name}) qualitative insights. Numerical hours & costs remain formula-driven."
        except Exception as exc:
            ai_notice = f"Deterministic Cost Engine used; external LLM insights unavailable ({type(exc).__name__}), fell back to built-in explanations."

    additional_costs = []
    if contingency_amount > 0:
        additional_costs.append(
            {
                "label": f"Contingency & Risk Allowance ({effective_contingency_pct:.0f}%)",
                "amount": contingency_amount,
                "reason": contingency_reason,
            }
        )

    estimate_doc = {
        "id": new_id(),
        "project_id": project_id,
        "project_name": project.get("name", ""),
        "currency": currency,
        "ai_mode": ai_mode,
        "ai_model": ai_model,
        "ai_notice": ai_notice,
        "is_estimate": True,
        "disclaimer": "ESTIMATE ONLY — Transparent feasibility projection based on current requirements and configured rates. Official project budget and deadline do not change automatically.",
        "project_type": project_type,
        "overall_complexity": overall_complexity,
        "complexity_analysis": complexity_analysis,
        "total_engineering_hours": total_hours,
        "base_hours_subtotal": base_hours_subtotal,
        "module_cost_subtotal": module_cost_subtotal,
        "additional_costs": additional_costs,
        "contingency_percent": effective_contingency_pct,
        "contingency_amount": contingency_amount,
        "contingency_reason": contingency_reason,
        "estimated_cost_min": float(estimated_min),
        "estimated_cost_max": float(estimated_max),
        "estimated_cost_midpoint": float(estimated_midpoint),
        "modules": computed_modules,
        "why_this_budget": why_factors,
        "missing_requirements": missing_findings_out,
        "confirmed_optional_modules": confirmed_opt,
        "budget_variance": budget_variance,
        "timeline_feasibility": timeline_feasibility,
        "ai_recommendations": ai_recommendations,
        "config_used": cfg,
        "created_by_id": current_user["id"],
        "created_by_name": current_user["name"],
        "created_at": now,
    }

    await db.project_estimates.insert_one(dict(estimate_doc))
    estimate_doc.pop("_id", None)
    return estimate_doc
